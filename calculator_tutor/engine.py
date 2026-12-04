"""One action per demonstration. No input in restoration/practice/check/next."""
from collections import deque
from dataclasses import dataclass
import json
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
        self.started = time.monotonic()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.open('x', encoding='utf-8').close()
        if checkpoint_path is not None:
            checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
            checkpoint_path.open('x', encoding='utf-8').close()

    def add(self, op, session, result, step=None, confidence=None, verification_status=None):
        self.sequence += 1
        self.events.append(dict(sequence=self.sequence, op=op, step=session.index if step is None else step,
                                phase=session.phase, result=result,
                                elapsed_ms=min(99_999_999, max(0, round((time.monotonic() - self.started) * 1000))),
                                confidence=confidence or ('verified' if session.checked is True else 'unknown')))
        if session.plan is not None:
            index = session.index if step is None else step
            plan = session.plan
            status = verification_status or session.verification_status
            self.events[-1].update(session_id=session.session_id, lesson_id=plan.lesson_id,
                lesson_version=plan.lesson_version, lesson_sha256=plan.lesson_sha256,
                passport_sha256=plan.passport_sha256,
                application=plan.application, application_version=plan.application_version,
                step_id=plan.steps[index].step_id, verification_status=status.value,
                expected_state_id=plan.steps[index].step_id+'.after', data_origin='synthetic')
            self.checkpoint = dict(session_id=session.session_id, lesson_id=plan.lesson_id,
                lesson_version=plan.lesson_version, lesson_sha256=plan.lesson_sha256,
                passport_sha256=plan.passport_sha256, application=plan.application,
                application_version=plan.application_version,
                index=session.index, step_id=session.step.step_id, phase=session.phase,
                verification_status=session.verification_status.value, auto_resume=False)
        if self.path is not None:
            data = ''.join(json.dumps(e, ensure_ascii=True) + '\n' for e in self.events)
            if len(data.encode()) > 65536:
                raise ValueError('JOURNAL_LIMIT')
            self.path.write_text(data, encoding='utf-8')
        if self.checkpoint_path is not None and self.checkpoint is not None:
            temporary = self.checkpoint_path.with_suffix('.next')
            with temporary.open('x', encoding='utf-8') as stream:
                json.dump(self.checkpoint, stream, ensure_ascii=True)
            temporary.replace(self.checkpoint_path)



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
        if self.simulation is not True or plan.data_origin != 'synthetic':
            raise ValueError('BLOCKED_REAL_PASSPORT')
        if self.plan is not None and self.plan is not plan:
            raise ValueError('LESSON_REBIND_FORBIDDEN')
        self.plan = plan

    def require_step(self, step):
        if self.plan is not None and not any(step is item for item in self.plan.steps):
            raise ValueError('STEP_NOT_IN_VALIDATED_LESSON')

    def check_result(self, step):
        self.require_step(step)
        self.require_running()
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
        if step.before is not None and observation.state != step.before:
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
                if self.target.read_state() == step.after:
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
        return None if value is None else value == step.after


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
