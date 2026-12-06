"""One action per demonstration. No input in restoration/practice/check/next."""
from collections import deque
from dataclasses import dataclass
import json
import hashlib
import os
import tempfile
import re
import threading
import time

from .flash import FlashLease
from .lesson import LessonSession, VerificationStatus, ResultObservation


class Stopped(RuntimeError):
    pass


class RestoreRequired(ValueError):
    """No automated input was sent; explicit manual reset is required."""
    pass


@dataclass(frozen=True)
class Observation:
    rect: object
    state: tuple | None
    captured: float
    button: object


class Journal:
    """Only lesson events; never window identities, display strings or keystrokes."""
    def __init__(self, path=None, checkpoint_path=None):
        self.path = path
        self.checkpoint_path = checkpoint_path
        self.checkpoint = None
        self.events = deque(maxlen=160)
        self.sequence = 0
        self.failed = False
        self.started = time.monotonic()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.open('x', encoding='utf-8').close()
        if checkpoint_path is not None and (path is None or checkpoint_path.resolve() == path.resolve()):
            raise ValueError('CHECKPOINT_REQUIRES_DISTINCT_JOURNAL')
        if checkpoint_path is not None:
            checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            checkpoint_path.open('x', encoding='utf-8').close()

    def add(self, op, session, result, step=None, confidence=None, verification_status=None):
        if self.failed:
            raise ValueError('JOURNAL_FAILED')
        sequence = self.sequence + 1
        event = dict(sequence=sequence, op=op, step=session.index if step is None else step,
                                phase=session.phase, result=result,
                                elapsed_ms=min(99_999_999, max(0, round((time.monotonic() - self.started) * 1000))),
                                confidence=confidence or ('verified' if session.checked is True else 'unknown'))
        if session.plan is not None:
            index = session.index if step is None else step
            plan = session.plan
            status = verification_status or session.verification_status
            event.update(session_id=session.session_id, lesson_id=plan.lesson_id,
                lesson_version=plan.lesson_version, lesson_sha256=plan.lesson_sha256,
                passport_sha256=plan.passport_sha256,
                application=plan.application, application_version=plan.application_version,
                step_id=plan.steps[index].step_id, verification_status=status.value,
                expected_state_id=plan.steps[index].step_id+'.after', data_origin='synthetic')
            event['state'] = dict(sequence=sequence, session_id=session.session_id, lesson_id=plan.lesson_id,
                lesson_version=plan.lesson_version, lesson_sha256=plan.lesson_sha256,
                passport_sha256=plan.passport_sha256, application=plan.application,
                application_version=plan.application_version,
                index=session.index, step_id=session.step.step_id, phase=session.phase,
                verification_status=session.verification_status.value, auto_resume=False)
            if plan.data_origin=='native-reviewed':
                event['data_origin']=plan.data_origin
                for value in (event,event['state']):
                    value.update(execution_scope='offline-rehearsal',provenance_sha256=plan.provenance_sha256)
        pending = deque(self.events, maxlen=160)
        pending.append(event)
        data = ''.join(json.dumps(e, ensure_ascii=True) + '\n' for e in pending).encode('utf-8')
        if len(data) > 65536:
            self.failed = True
            raise ValueError('JOURNAL_LIMIT')
        try:
            if self.path is not None:
                self._atomic_write(self.path, data)
            # Publication point: only the committed journal advances memory/sequence.
            self.events, self.sequence = pending, sequence
            checkpoint = self._derive(event, data)
            if self.checkpoint_path is not None and checkpoint is not None:
                self._atomic_write(self.checkpoint_path, self._encode(checkpoint))
            self.checkpoint = checkpoint
        except BaseException:
            self.failed = True
            raise

    @staticmethod
    def _encode(value):
        return (json.dumps(value, ensure_ascii=True, sort_keys=True) + '\n').encode('utf-8')

    @staticmethod
    def _atomic_write(path, data):
        """One owned temporary per write; no shared .next and no in-place truncation."""
        if path.is_symlink():
            raise ValueError('JOURNAL_SYMLINK_REJECTED')
        fd, name = tempfile.mkstemp(prefix=path.name + '.', suffix='.tmp', dir=path.parent)
        temporary = type(path)(name)
        try:
            with os.fdopen(fd, 'wb') as stream:
                fd = None
                if stream.write(data) != len(data):
                    raise OSError('JOURNAL_SHORT_WRITE')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            if fd is not None:
                os.close(fd)
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass  # Only our random temporary; never remove a pre-existing file.

    @staticmethod
    def _derive(event, data):
        if 'state' not in event:
            return None
        return dict(event['state'], journal_sha256=hashlib.sha256(data).hexdigest())

    @classmethod
    def rebuild_checkpoint(cls, path, checkpoint_path, plan):
        """Offline cache repair only. No session creation, action replay or auto-resume.

        The local committed journal is authoritative; checkpoint contents ignored.
        Malformed/torn data is rejected, never trimmed into a successful result.
        """
        from .portable import LessonPlan
        from object_repository.data import loads
        if type(plan) is not LessonPlan or not plan.validated:
            raise ValueError('VALIDATED_LESSON_REQUIRED')
        if path.is_symlink() or checkpoint_path.is_symlink() or path.resolve() == checkpoint_path.resolve():
            raise ValueError('INVALID_JOURNAL_PATH')
        with path.open('rb') as stream:
            raw = stream.read(65537)
        if not raw or len(raw)>65536 or not raw.endswith(b'\n'):
            raise ValueError('INVALID_JOURNAL')
        try:
            events = [loads(line) for line in raw.splitlines()]
            if not 1<=len(events)<=160:
                raise ValueError()
            prior = None
            for event in events:
                fields = {'sequence','op','step','phase','result','elapsed_ms','confidence',
                    'session_id','lesson_id','lesson_version','lesson_sha256','passport_sha256',
                    'application','application_version','step_id','verification_status',
                    'expected_state_id','data_origin','state'}
                state_fields = {'sequence','session_id','lesson_id','lesson_version','lesson_sha256',
                    'passport_sha256','application','application_version','index','step_id','phase',
                    'verification_status','auto_resume'}
                if plan.data_origin=='native-reviewed':
                    fields|={'execution_scope','provenance_sha256'}
                    state_fields|={'execution_scope','provenance_sha256'}
                    if any(v.get('execution_scope')!='offline-rehearsal' or v.get('provenance_sha256')!=plan.provenance_sha256
                           for v in (event,event.get('state',{}))):raise ValueError()
                    if event.get('verification_status')!='UNKNOWN' or event.get('state',{}).get('verification_status')!='UNKNOWN':raise ValueError()
                phases = {'unbound','restore','ready','showing','demonstrated','practice','complete','stopped'}
                if type(event) is not dict or set(event)!=fields:
                    raise ValueError()
                sequence, index, state = event['sequence'], event['step'], event['state']
                if (type(state) is not dict or set(state)!=state_fields
                        or type(sequence) is not int or sequence<1 or (prior is not None and sequence!=prior+1)
                        or type(index) is not int or not 0<=index<len(plan.steps)):
                    raise ValueError()
                if (type(event['session_id']) is not str or not re.fullmatch('[a-f0-9]{32}',event['session_id'])
                        or event['phase'] not in phases or state['phase']!=event['phase']
                        or event['data_origin']!=plan.data_origin or plan.data_origin not in ('synthetic','native-reviewed')
                        or event['op'] not in {'bind','ready','show','repeat','practice','check','next','stop','manual_confirmation'}
                        or event['result'] not in {'ok','self_reported','stopped','cancel_failed','blocked_before_input','blocked_or_unknown'}
                        or event['confidence'] not in {'verified','self_reported','unknown'}
                        or type(event['elapsed_ms']) is not int or not 0<=event['elapsed_ms']<=99_999_999):
                    raise ValueError()
                prior = sequence
                for key, value in (('session_id',events[0]['session_id']), ('lesson_id',plan.lesson_id),
                        ('lesson_version',plan.lesson_version), ('lesson_sha256',plan.lesson_sha256),
                        ('passport_sha256',plan.passport_sha256), ('application',plan.application),
                        ('application_version',plan.application_version)):
                    if event[key]!=value or state[key]!=value:
                        raise ValueError()
                step = plan.steps[index]
                if (event['step_id']!=step.step_id or event['expected_state_id']!=step.step_id+'.after'
                        or type(state['sequence']) is not int or state['sequence']!=sequence
                        or type(state['index']) is not int or not 0<=state['index']<len(plan.steps)
                        or state['step_id']!=plan.steps[state['index']].step_id or state['auto_resume'] is not False):
                    raise ValueError()
                for status, checked_step in ((event['verification_status'],step),
                                             (state['verification_status'],plan.steps[state['index']])):
                    if status not in {s.value for s in VerificationStatus}:
                        raise ValueError()
                    if status!='UNKNOWN' and checked_step.result_check.kind!='calculator_display_equals':
                        raise ValueError()
                if (event['confidence']=='verified') != (event['verification_status']=='VERIFIED'):
                    raise ValueError()
                if event['op']=='manual_confirmation' and event['verification_status']!='UNKNOWN':
                    raise ValueError()
                if event['op']=='next' and state['index']==index+1:
                    if state['verification_status']!='UNKNOWN': raise ValueError()
                elif state['index']!=index or state['verification_status']!=event['verification_status']:
                    raise ValueError()
            checkpoint = cls._derive(events[-1],raw)
        except (ValueError,TypeError,KeyError,AttributeError):
            raise ValueError('INVALID_JOURNAL') from None
        cls._atomic_write(checkpoint_path, cls._encode(checkpoint))
        return checkpoint


class Executor:
    def __init__(self, target, backend, stop_event, allow_input=False,
                 clock=time.monotonic, sleep=time.sleep, lease_factory=FlashLease, simulation=False):
        self.target, self.backend, self.stop_event = target, backend, stop_event
        self.allow_input, self.clock, self.sleep = allow_input, clock, sleep
        self.lease_factory = lease_factory
        self.simulation, self.plan = simulation, None
        self.lease = None
        self.commit_lock = threading.RLock()

    def bind_plan(self, plan):
        from .portable import LessonPlan
        if type(plan) is not LessonPlan or not plan.validated:
            raise ValueError('VALIDATED_LESSON_REQUIRED')
        if plan.data_origin=='native-reviewed':
            if self.simulation is not True or not plan.provenance_sha256 or self.allow_input:
                raise ValueError('NATIVE_EXECUTION_GATE_CLOSED')
        elif self.simulation is not True or plan.data_origin!='synthetic':
            raise ValueError('BLOCKED_REAL_PASSPORT')
        if self.plan is not None and self.plan is not plan:
            raise ValueError('LESSON_REBIND_FORBIDDEN')
        self.plan = plan

    def matches(self, state, expected):
        """Target may narrow comparison (pywinauto: display only, by permission scope)."""
        if getattr(type(self.target), 'DISPLAY_ONLY_STATE', False) is True:
            return self.target.state_matches(state, expected)
        return state == expected

    def require_step(self, step):
        if self.plan is not None and not any(step is item for item in self.plan.steps):
            raise ValueError('STEP_NOT_IN_VALIDATED_LESSON')

    def check_result(self, step):
        self.require_step(step)
        self.require_running()
        if self.plan is not None and self.plan.data_origin=='native-reviewed':
            # A structural passport is not approval of dynamic display semantics.
            self.target.guard()
            self.require_running()
            return VerificationStatus.UNKNOWN
        check = step.result_check
        if check is None or check.kind == 'manual_confirmation':
            return VerificationStatus.UNKNOWN
        if (check.kind != 'calculator_display_equals' or check.expected != '14'
                or self.simulation is not True):
            return VerificationStatus.UNKNOWN
        reader = getattr(self.target, 'observe_result', None)
        if not callable(reader): return VerificationStatus.UNKNOWN
        self.target.guard()
        try:
            value = reader(check.target_key)
        except Exception:
            self.require_running()
            self.target.guard()
            return VerificationStatus.UNKNOWN
        self.require_running()
        self.target.guard()
        if (type(value) is not ResultObservation or value.scope_verified is not True
                or value.evidence_origin != 'synthetic' or value.target_key != check.target_key
                or type(value.captured) not in (int,float) or not 0 <= self.clock()-value.captured <= .25
                or type(value.display) is not str or value.display not in ('0','9','5','14')):
            return VerificationStatus.UNKNOWN
        return VerificationStatus.VERIFIED if value.display == '14' else VerificationStatus.NOT_VERIFIED

    def cancel(self):
        self.stop_event.set()  # Set before waiting for a COM call/lock.
        lease = self.lease
        return lease.cancel() if lease is not None else True

    def require_running(self):
        if self.stop_event.is_set():
            raise Stopped('STOPPED')

    def fresh(self, step):
        self.require_step(step)
        self.require_running()
        observation = self.target.observe(step)
        self.require_running()
        if not 0 <= self.clock() - observation.captured <= 0.25:
            raise ValueError('STALE_OBSERVATION')
        if step.before is not None and not self.matches(observation.state, step.before):
            raise RestoreRequired('RESTORE_STATE_MISMATCH')
        self.target.guard()  # Native HWND/identity/foreground/geometry readback.
        return observation

    def demonstrate(self, step):
        if not self.allow_input:
            raise ValueError('DEMO_INPUT_NOT_AUTHORIZED')
        self.require_running()
        if not self.target.foreground():
            self.target.request_focus()  # Only after explicit, confirmed Show.
        # A denied activation request never bypasses the foreground guard.
        for _ in range(100):
            self.require_running()
            if self.target.foreground():
                break
            self.sleep(0.05)
        else:
            raise ValueError('FOCUS_TIMEOUT')
        first = self.fresh(step)
        lease = self.lease_factory(self.backend)
        self.lease = lease
        guard_done = threading.Event()
        failure = []
        last_fresh = [first.captured]

        def watch():
            try:
                for _ in range(100):
                    if guard_done.wait(0.05):
                        return
                    self.require_running()
                    self.target.guard()
                    if self.clock() - last_fresh[0] > 0.25:
                        raise ValueError('STALE_OBSERVATION')
                raise TimeoutError('FLASH_WATCHDOG')
            except BaseException:
                failure.append(True)
                lease.cancel()

        monitor = threading.Thread(target=watch, name='calculator-lesson-guard', daemon=True)
        try:
            self.require_running()
            lease.start(first.rect)
            monitor.start()
            for _ in range(80):
                self.require_running()
                if failure:
                    raise ValueError('FOREGROUND_OR_TARGET_CHANGED')
                if lease.done.is_set():
                    break
                observation = self.fresh(step)
                if observation.rect != first.rect:
                    raise ValueError('CONTROL_GEOMETRY_CHANGED')
                last_fresh[0] = observation.captured
                self.sleep(0.05)
            else:
                raise TimeoutError('FLASH_TIMEOUT')
            if lease.cancel() is not True or failure:
                raise ValueError('FLASH_CANCEL_NOT_ACKNOWLEDGED')
            guard_done.set()
            monitor.join(timeout=0.4)
            if monitor.is_alive() or failure:
                raise ValueError('FOREGROUND_OR_TARGET_CHANGED')
            # Reacquire the actual control and revalidate state after the hint.
            current = self.fresh(step)
            if current.rect != first.rect:
                raise ValueError('CONTROL_GEOMETRY_CHANGED')
            with self.commit_lock:
                self.require_running()
                self.target.guard()
                if not 0 <= self.clock() - current.captured <= 0.25:
                    raise ValueError('STALE_OBSERVATION')
                # Ready-made Windows-MCP UIA Invoke, no mouse/key injection.
                if self.target.invoke(current.button) is not True:
                    raise ValueError('INVOKE_RESULT_UNKNOWN')
            self.require_running()
            # Do not retry an action if the provider is slow or returned an error.
            for _ in range(10):
                self.require_running()
                self.target.guard()
                if self.matches(self.target.read_state(), step.after):
                    return True
                self.sleep(0.05)
            raise ValueError('POSTCONDITION_NOT_CONFIRMED')
        finally:
            guard_done.set()
            ack = lease.cancel()
            if monitor.ident is not None:
                monitor.join(timeout=0.4)
            self.lease = None
            if ack is not True or monitor.is_alive():
                self.stop_event.set()
                raise ValueError('CLEANUP_NOT_CONFIRMED')

    def check(self, step):
        self.require_step(step)
        self.require_running()
        value = self.target.read_state()  # No foreground requirement for read-only check.
        return None if value is None else self.matches(value, step.after)


class Engine:
    def __init__(self, executor, journal=None, start_index=0, plan=None):
        self.executor = executor
        if plan is not None: executor.bind_plan(plan)
        self.session = LessonSession(start_index, plan)
        self.journal = journal or Journal()

    def record(self, *args, **kwargs):
        try:
            self.journal.add(*args, **kwargs)
        except BaseException:
            self.session.stop()
            self.executor.cancel()
            raise

    def confirm_manual(self, confirmed):
        s = self.session
        self.executor.require_running()
        if (s.plan is None or s.phase != 'practice' or confirmed is not True
                or s.step.result_check.kind != 'manual_confirmation'):
            raise ValueError('MANUAL_CONFIRMATION_NOT_ALLOWED')
        s.manual_confirmed = True
        s.checked, s.verification_status = None, VerificationStatus.UNKNOWN
        self.record('manual_confirmation', s, 'self_reported', confidence='self_reported')
        return s.view()

    def handle(self, op, confirmed=False):
        s = self.session
        action_index, prior_check = s.index, s.checked
        prior_status, prior_manual = s.verification_status, s.manual_confirmed
        if op == 'stop':
            ack = self.executor.cancel()
            s.stop()
            self.record(op, s, 'stopped' if ack else 'cancel_failed')
            return s.view()
        self.executor.require_running()
        if s.phase in ('stopped', 'complete'):
            raise ValueError('SESSION_FINISHED')
        if op == 'bind':
            if s.phase != 'unbound':
                raise ValueError('INVALID_TRANSITION')
            try:
                self.executor.target.bind()
            except BaseException:
                s.stop()
                self.executor.cancel()
                self.record(op, s, 'blocked_or_unknown')
                raise
            s.bound()
        elif op == 'ready':
            if s.phase != 'restore' or confirmed is not True:
                raise ValueError('RESTORATION_CONFIRMATION_REQUIRED')
            try:
                self.executor.target.refresh_geometry()
            except BaseException:
                s.stop()
                self.executor.cancel()
                self.record(op, s, 'blocked_or_unknown')
                raise
            s.ready(confirmed)
        elif op == 'show':
            s.begin_demo()
            try:
                self.executor.demonstrate(s.step)
                self.executor.require_running()
                s.demonstrated()
            except RestoreRequired:
                if self.executor.stop_event.is_set():
                    s.stop()
                    raise Stopped('STOPPED')
                s.phase, s.mode, s.checked = 'restore', 'demo', None
                s.message = 'Исходное состояние не совпало. Восстановите его вручную: ' + s.step.restore
                self.record(op, s, 'blocked_before_input')
                raise
            except BaseException:
                s.stop()  # Never retry/restore after an uncertain delivered input.
                self.executor.cancel()
                self.record(op, s, 'blocked_or_unknown')
                raise
        elif op in ('repeat', 'practice'):
            s.restore('demo' if op == 'repeat' else 'practice')
        elif op == 'check':
            if s.phase != 'practice':
                raise ValueError('CHECK_ONLY_IN_PRACTICE')
            try:
                if s.plan is None:
                    s.checked = self.executor.check(s.step)
                else:
                    s.verification_status = self.executor.check_result(s.step)
                    s.checked = {VerificationStatus.VERIFIED:True, VerificationStatus.NOT_VERIFIED:False, VerificationStatus.UNKNOWN:None}[s.verification_status]
            except BaseException:
                s.stop()
                self.executor.cancel()
                self.record(op, s, 'blocked_or_unknown')
                raise
            s.message = ('Результат совпал. «Далее» выбираете вы.' if s.checked is True else
                         'Результат не совпал. Повторите практику.' if s.checked is False else
                         'Результат не удалось проверить. Можно перейти дальше без подтверждённого результата.')
        elif op == 'next':
            s.next(confirmed)
        else:
            raise ValueError('INVALID_OPERATION')
        confidence = ('verified' if prior_check is True else 'self_reported' if prior_manual else 'unknown') if op == 'next' else None
        self.record(op, s, 'ok', step=action_index, confidence=confidence, verification_status=prior_status if op == 'next' else None)
        return s.view()
