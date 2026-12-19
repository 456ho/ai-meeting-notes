import threading
from enum import Enum


class MeetingState(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    PAUSED = "paused"
    FINALIZING = "finalizing"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


TRANSITIONS = {
    MeetingState.IDLE: {MeetingState.RECORDING},
    MeetingState.RECORDING: {MeetingState.PAUSED, MeetingState.FINALIZING, MeetingState.FAILED},
    MeetingState.PAUSED: {MeetingState.RECORDING, MeetingState.FINALIZING, MeetingState.FAILED},
    MeetingState.FINALIZING: {MeetingState.COMPLETED, MeetingState.PARTIAL, MeetingState.FAILED},
    MeetingState.COMPLETED: {MeetingState.IDLE},
    MeetingState.PARTIAL: {MeetingState.FINALIZING, MeetingState.IDLE},
    MeetingState.FAILED: {MeetingState.IDLE, MeetingState.FINALIZING},
}


class StateMachine:
    def __init__(self, on_change=None):
        self._state = MeetingState.IDLE
        self._on_change = on_change
        self._lock = threading.Lock()

    @property
    def state(self):
        with self._lock:
            return self._state

    def can_transition(self, target):
        if isinstance(target, str):
            target = MeetingState(target)
        with self._lock:
            return target in TRANSITIONS.get(self._state, set())

    def transition(self, target):
        if isinstance(target, str):
            target = MeetingState(target)
        with self._lock:
            if target not in TRANSITIONS.get(self._state, set()):
                raise ValueError(
                    f"Invalid transition: {self._state.value} → {target.value}"
                )
            old = self._state
            self._state = target
        if self._on_change:
            self._on_change(old, target)
        return target

    @property
    def is_recording(self):
        return self._state in (MeetingState.RECORDING, MeetingState.PAUSED)

    @property
    def is_busy(self):
        return self._state in (
            MeetingState.RECORDING,
            MeetingState.PAUSED,
            MeetingState.FINALIZING,
        )
