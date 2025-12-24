from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class RegistrationStates(StatesGroup):
    waiting_for_channel = State()


class SubmissionStates(StatesGroup):
    waiting_for_media = State()


class ModerationStates(StatesGroup):
    waiting_for_rejection_reason = State()
