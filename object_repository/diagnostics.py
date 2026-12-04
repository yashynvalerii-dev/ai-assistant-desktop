"""Closed Scanner diagnostic contract; never transport exception/provider text.

The reason list is explicit and reviewed with the emitting code. This module has
no GUI/provider imports. T-006's existing error contract is deliberately unchanged.
"""
import re
import json
import subprocess

# Literal codes in the existing Scanner, including offline validators.
REASONS = frozenset("""
APPLICATION_METADATA_CHANGED APPLICATION_VERSION_CHANGED APPLICATION_VERSION_UNAVAILABLE
BASELINE_APPLICATION_MISMATCH BASELINE_KEYS_INVALID BASELINE_SCHEMA_REJECTED
BUILDER_PROVENANCE_MISMATCH CAPTURE_BYTE_LIMIT CAPTURE_FAILED CHILD_CONTEXT_REQUIRED
CONTEXT_HASH_MISMATCH CONTEXT_LIMIT CONTEXT_MANIFEST_INVALID CONTEXT_NOT_FOREGROUND
CONTEXT_NOT_IN_POLICY CONTEXT_PARENT_CYCLE CONTEXT_POLICY_CHANGED CONTEXT_RELATION_MISSING
CONTEXT_ROOT_CLASS_MISMATCH CONTEXT_VISIT_BUDGET_EXHAUSTED CONTEXT_WINDOW_UNAVAILABLE
DENIED_LABEL_HAS_DATA DUPLICATE_CONTEXT DUPLICATE_KEY DUPLICATE_VISIT EMPTY_LABEL
EXACT_STATIC_SELECTOR_REQUIRED EXECUTABLE_MISMATCH EXECUTABLE_REQUIRED
EXISTING_PYTHON_31410_REQUIRED EXPECTED_VERSION_REQUIRED EXPORT_BYTE_LIMIT FINAL_POLICY_CHANGED
FINAL_POLICY_REQUIRED FINAL_REOPEN_CONFIRMATION_MISMATCH FOREIGN_CONTEXT_PROCESS
FOREIGN_OWNER_CHAIN FOREIGN_UIA_PROCESS HASH_MISMATCH HUMAN_CONTEXT_CONFIRMATION_REQUIRED
IDENTIFIER_REVIEW_REQUIRED INVALID_ALLOWED_NAMES INVALID_APPLICATION INVALID_CHILDREN
INVALID_CONTEXT INVALID_CONTEXT_EVIDENCE INVALID_CONTEXT_KIND INVALID_CONTEXT_REQUEST
INVALID_CONTEXT_SELECTION INVALID_CONTROL_TYPE INVALID_COVERAGE INVALID_FINAL_POLICY_PIN
INVALID_HWND INVALID_JSON INVALID_LABEL INVALID_LABEL_EVIDENCE INVALID_LABEL_POLICY
INVALID_LOCALE INVALID_MANIFEST INVALID_MEANING_EVIDENCE INVALID_METADATA_EVIDENCE
INVALID_NAME_CONFIRMATION INVALID_NAME_RULE INVALID_NAME_SELECTOR INVALID_NODE_FIELDS
INVALID_NODE_STATE INVALID_NODE_STRING INVALID_PATTERN_EVIDENCE INVALID_PHASE_BUDGET
INVALID_SHORTCUT INVALID_TOOL_EVIDENCE INVALID_UNSUPPORTED_CONTEXT INVALID_VERSION
INVALID_VISIT_EVIDENCE INVALID_VISIT_ID INVALID_VISIT_PURPOSE INVALID_VISIT_TREE
INVALID_WINDOW_SESSION JSON_BYTE_LIMIT LABEL_AND_IDENTIFIER_REVIEW_REQUIRED
LABEL_RULE_EVIDENCE_MISMATCH LEGACY_STRUCTURAL_JOIN_FAILED MAIN_CONTEXT_NOT_FOREGROUND
MAIN_PAIR_REQUIRED MAIN_RELATION_INVALID MAIN_SESSION_IDENTITY_CHANGED MAIN_SESSION_UNAVAILABLE
MIXED_FINAL_POLICIES MIXED_WINDOW_SESSIONS NONFINITE_JSON NO_ID_NAME_SCOPE_UNPROVEN
NO_SNAPSHOTS ONE_MAIN_CONTEXT_REQUIRED ONE_ROOT_REQUIRED ONE_WINDOW_REQUIRED
OUTSIDE_SELECTED_WINDOW OWNED_CHILD_CONTEXT_REQUIRED OWNED_CONTEXT_NOT_UNIQUE_OR_UNSUPPORTED
OWNED_ENUMERATION_LIMIT OWNED_WINDOW_LIMIT OWNER_CHAIN_UNPROVEN OWN_WORKER_CLEANUP_FAILED
PASSPORT_HASH_MISMATCH PASSWORD_ROOT_EXCLUDED PASSWORD_STATUS_UNKNOWN
PHASE_BUDGET_REQUIRED_FOR_VERSION_PIN PHASE_BUDGET_SESSION_REQUIRED POLICY_BYTE_LIMIT
POLICY_CHANGED_BEFORE_CAPTURE POLICY_HASH_MISMATCH PRELIMINARY_BUDGET_EXHAUSTED_OR_CLOSED
PRELIMINARY_CONTEXT_REQUIRED PRELIMINARY_MUST_DENY_NAMES PRELIMINARY_NOT_FINAL_EVIDENCE
PRIVATE_LABEL PRIVATE_ROOT_IDENTIFIER PROVIDER_STRUCTURE_FIELDS PROVIDER_STRUCTURE_INVALID
PROVIDER_STRUCTURE_TYPES RULE_LIMIT SCAN_DEADLINE SELECTED_WINDOW_NOT_FOREGROUND
SELECTED_WINDOW_UNAVAILABLE SEMANTIC_KEY_COLLISION SESSION_EXECUTABLE_MISMATCH
SESSION_SYMLINK_REJECTED SNAPSHOT_BYTE_OR_COUNT_LIMIT SNAPSHOT_COUNT_LIMIT
SOURCE_DIRECTORY_OR_ZIP_REQUIRED STATIC_CONTEXT_REQUIRED_FOR_NAMES STATIC_LABEL_PROOF_REQUIRED
STRUCTURAL_KEY_COLLISION THREAD_ENUMERATION_LIMIT TOTAL_VISIT_BYTE_LIMIT TREE_LIMIT
TWO_BOUNDED_SAMPLES_REQUIRED TWO_VISITS_WITH_REOPEN_CONFIRMATION_REQUIRED UIA_ROOT_MISMATCH
UNAPPROVED_EXPORTED_LABEL UNKNOWN_ERROR UNSAFE_EXPORT_FILE UNSAFE_LABEL UNSAFE_NAME_TYPE
UNSAFE_SHORTCUT UNSAFE_SNAPSHOT_FILE UNSAFE_ZIP_NAME UNSUPPORTED_CAPTURE
UNSUPPORTED_VISIT_SCHEMA VIEW_CONTEXT_INCOMPLETE VIEW_LABEL_NOT_UNIQUE
VIEW_MAIN_RELATION_REQUIRED VIEW_ONLY_NAME_TYPE VIEW_PASSWORD_STATE_CHANGED
VIEW_REQUIRES_PINNED_MAIN VIEW_REQUIRES_VERSIONED_PHASE_SESSION VIEW_ROOT_NOT_UNIQUE_OR_MISSING
VIEW_ROOT_NOT_VISIBLE VIEW_ROOT_REQUIRED_FOR_FINAL VIEW_STATIC_SCOPE_UNPROVEN
VIEW_STRUCTURE_CHANGED VISIT_COUNT_LIMIT VISIT_TOTAL_LIMIT WINDOW_IDENTITY_OR_GEOMETRY_CHANGED
WINDOW_SESSION_ATTEMPT_LIMIT WINDOW_SESSION_EXPIRED WORKER_TIMEOUT ZIP_BYTE_LIMIT
ZIP_MEMBER_LIMIT ZIP_RESOURCE_LIMIT
INVALID_STRUCTURAL_FEATURES PRIVATE_STRUCTURAL_FEATURES INVALID_STRUCTURAL_PATTERNS
INVALID_STRUCTURAL_LOCATOR STRUCTURAL_CHAIN_LIMIT STRUCTURAL_CHILD_LIMIT
INVALID_STRUCTURAL_CHILDREN DUPLICATE_STRUCTURAL_CHILD STRUCTURAL_ANCESTOR_NOT_UNIQUE_OR_MISSING
STRUCTURAL_TARGET_NOT_UNIQUE_OR_MISSING STRUCTURAL_NAMES_FORBIDDEN STRUCTURAL_ROOT_CLASS_MISMATCH
PAUSE_ENVIRONMENT_UNKNOWN PAUSE_CLOCK_DISCONTINUITY PAUSE_RESUME_DETECTED
PAUSE_SESSION_NOT_ACTIVE PAUSE_LOCKED_OR_SECURE_DESKTOP INVALID_FOREGROUND_DIAGNOSTIC
INVALID_FOREGROUND_REQUEST
INVALID_ENVIRONMENT_REPORT
INVALID_ENVIRONMENT_REQUEST
""".split())
STAGES = frozenset(('validation', 'binding', 'uia', 'root', 'metadata',
                    'sample_1', 'sample_2', 'final_guard', 'unknown'))
MAX_DIAGNOSTIC_BYTES = 256


ENVIRONMENT_SUBREASONS = frozenset(('API_RESOLUTION', 'WTS_QUERY', 'WTS_SHAPE',
    'WTS_RELEASE', 'DESKTOP_HANDLE', 'DESKTOP_IO_QUERY', 'DESKTOP_IO_SHAPE',
    'CLOCK_QUERY', 'SAMPLE_SHAPE', 'CLOCK_SAMPLE_WINDOW', 'UNKNOWN'))


ENVIRONMENT_API_STEPS = frozenset((
    'CTYPES_IMPORT', 'DLL_LOAD_USER32', 'DLL_LOAD_KERNEL32', 'DLL_LOAD_WTSAPI32',
    'EXPORT_GET_CURRENT_THREAD_ID', 'SIGNATURE_GET_CURRENT_THREAD_ID',
    'EXPORT_GET_THREAD_DESKTOP', 'SIGNATURE_GET_THREAD_DESKTOP',
    'EXPORT_GET_USER_OBJECT_INFORMATION_W', 'SIGNATURE_GET_USER_OBJECT_INFORMATION_W',
    'EXPORT_WTS_QUERY_SESSION_INFORMATION_W', 'SIGNATURE_WTS_QUERY_SESSION_INFORMATION_W',
    'EXPORT_WTS_FREE_MEMORY', 'SIGNATURE_WTS_FREE_MEMORY',
    'EXPORT_QUERY_INTERRUPT_TIME', 'SIGNATURE_QUERY_INTERRUPT_TIME',
    'EXPORT_QUERY_UNBIASED_INTERRUPT_TIME', 'SIGNATURE_QUERY_UNBIASED_INTERRUPT_TIME',
    'DLL_LOAD_REALTIME_APISET', 'EXPORT_QUERY_INTERRUPT_TIME_APISET',
    'SIGNATURE_QUERY_INTERRUPT_TIME_APISET', 'UNKNOWN'))

INTERRUPT_TIME_SOURCES = frozenset(('KERNEL32', 'REALTIME_APISET_L1_1_1'))


def safe_api_step(value):
    return value if type(value) is str and value in ENVIRONMENT_API_STEPS else 'UNKNOWN'


def safe_subreason(value):
    return value if type(value) is str and value in ENVIRONMENT_SUBREASONS else 'UNKNOWN'


class EnvironmentPause(ValueError):
    def __init__(self, subreason='UNKNOWN', api_step=None):
        super().__init__('PAUSE_ENVIRONMENT_UNKNOWN')
        self.environment_subreason = safe_subreason(subreason)
        self.environment_api_step = safe_api_step(api_step) if self.environment_subreason == 'API_RESOLUTION' and api_step is not None else None


def reason_for(error):
    if type(error) is EnvironmentPause:
        return 'PAUSE_ENVIRONMENT_UNKNOWN'
    # Do not call str() on arbitrary provider exceptions, nor expose class names.
    if type(error) is ValueError and len(error.args) == 1:
        code = error.args[0]
        if type(code) is str and code in REASONS:
            return code
    if isinstance(error, subprocess.TimeoutExpired):
        return 'WORKER_TIMEOUT'
    return 'UNKNOWN_ERROR'


def safe_fields(reason, stage, completed):
    return (reason if type(reason) is str and reason in REASONS else 'UNKNOWN_ERROR',
            stage if type(stage) is str and stage in STAGES else 'unknown',
            completed if type(completed) is int and 0 <= completed <= 2 else 0)


class CaptureFailure(ValueError):
    """Fixed category with separately validated, bounded IPC fields."""
    def __init__(self, reason='UNKNOWN_ERROR', stage='unknown', completed=0, environment_subreason=None, environment_api_step=None):
        super().__init__('CAPTURE_FAILED')
        self.reason, self.stage, self.completed = safe_fields(reason, stage, completed)
        self.environment_subreason = (safe_subreason(environment_subreason)
            if self.reason == 'PAUSE_ENVIRONMENT_UNKNOWN' and environment_subreason is not None else None)
        self.environment_api_step = safe_api_step(environment_api_step) if self.environment_subreason == 'API_RESOLUTION' and environment_api_step is not None else None


def worker_diagnostic(error, stage, completed):
    reason, stage, completed = safe_fields(reason_for(error), stage, completed)
    suffix = ':' + safe_subreason(error.environment_subreason) if type(error) is EnvironmentPause else ''
    if type(error) is EnvironmentPause and error.environment_subreason == 'API_RESOLUTION' and error.environment_api_step is not None:
        suffix += ':' + safe_api_step(error.environment_api_step)
    return f'CAPTURE_FAILED:{reason}:{stage}:{completed}{suffix}\n'


def parse_worker_diagnostic(raw):
    # Match the entire bounded stderr, never an accepted prefix before raw text.
    if type(raw) is bytes and len(raw) <= MAX_DIAGNOSTIC_BYTES:
        match = re.fullmatch(rb'CAPTURE_FAILED:([A-Z_]{1,64}):([a-z_0-9]{1,24}):([0-2])(?::([A-Z_]{1,32})(?::([A-Z0-9_]{1,64}))?)?\r?\n', raw)
        if match:
            reason, stage = (s.decode('ascii') for s in match.groups()[:2])
            if reason in REASONS and stage in STAGES:
                sub = match[4].decode('ascii') if match[4] else None
                if sub is None or reason == 'PAUSE_ENVIRONMENT_UNKNOWN' and sub in ENVIRONMENT_SUBREASONS:
                    api_step = match[5].decode('ascii') if match[5] else None
                    if api_step is None or sub == 'API_RESOLUTION' and api_step in ENVIRONMENT_API_STEPS:
                        return CaptureFailure(reason, stage, int(match[3]), sub, api_step)
    return CaptureFailure()


def environment_report(error=None):
    code = 'READY' if error is None else reason_for(error)
    sub = None
    if type(error) is EnvironmentPause:
        sub = safe_subreason(error.environment_subreason)
    elif type(error) is CaptureFailure:
        code, _, _ = safe_fields(error.reason, error.stage, error.completed)
        if code == 'PAUSE_ENVIRONMENT_UNKNOWN':
            sub = safe_subreason(error.environment_subreason)
    if code == 'PAUSE_ENVIRONMENT_UNKNOWN' and sub is None:
        sub = 'UNKNOWN'
    result = {'schemaVersion': 'environment-check-1', 'code': code, 'environmentSubreason': sub}
    if sub == 'API_RESOLUTION' and type(error) in (EnvironmentPause, CaptureFailure) and error.environment_api_step is not None:
        result['environmentApiStep'] = safe_api_step(error.environment_api_step)
    return result


def validate_environment_report(value):
    if (type(value) is not dict or not {'schemaVersion', 'code', 'environmentSubreason'} <= set(value) <= {'schemaVersion', 'code', 'environmentSubreason', 'environmentApiStep', 'checkScope', 'interruptTimeSource'}
            or value['schemaVersion'] != 'environment-check-1'
            or type(value['code']) is not str or value['code'] not in REASONS | {'READY', 'STOPPED'}
            or (value['code'] == 'PAUSE_ENVIRONMENT_UNKNOWN' and
                (type(value['environmentSubreason']) is not str or value['environmentSubreason'] not in ENVIRONMENT_SUBREASONS))
            or value['code'] != 'PAUSE_ENVIRONMENT_UNKNOWN' and value['environmentSubreason'] is not None):
        raise ValueError('INVALID_ENVIRONMENT_REPORT')
    if ('environmentApiStep' in value and (value['code'] != 'PAUSE_ENVIRONMENT_UNKNOWN' or value['environmentSubreason'] != 'API_RESOLUTION'
            or type(value['environmentApiStep']) is not str or value['environmentApiStep'] not in ENVIRONMENT_API_STEPS)
            or 'checkScope' in value and (type(value['checkScope']) is not str or value['checkScope'] != 'API_PREPARATION')):
        raise ValueError('INVALID_ENVIRONMENT_REPORT')
    if 'interruptTimeSource' in value and (value['code'] != 'READY' or value.get('checkScope') != 'API_PREPARATION'
            or type(value['interruptTimeSource']) is not str or value['interruptTimeSource'] not in INTERRUPT_TIME_SOURCES):
        raise ValueError('INVALID_ENVIRONMENT_REPORT')
    return value


def format_error(error):
    if type(error) is EnvironmentPause:
        return json.dumps(environment_report(error), sort_keys=True)
    if type(error) is CaptureFailure:
        # Revalidate even typed exceptions at the final output boundary.
        reason, stage, completed = safe_fields(error.reason, error.stage, error.completed)
        if reason == 'PAUSE_ENVIRONMENT_UNKNOWN' and error.environment_subreason is not None:
            return json.dumps(dict(environment_report(error), stage=stage, completed=completed), sort_keys=True)
        return f'CAPTURE_FAILED:{reason}:{stage}:{completed}'
    return reason_for(error)
