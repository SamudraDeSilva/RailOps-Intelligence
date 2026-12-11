"""Store the collector pairing key in the per-user macOS Keychain.

Only the non-secret launcher settings are written to JSON. A missing or
unexpected keyring backend is an error; there is deliberately no plain-text
credential fallback.
"""
from __future__ import annotations

import sys

SERVICE = 'uk.railops.intelligence.collector.pairing.1.0.3'
ACCOUNT = 'operational-intelligence-local-user'


def _backend():
    if sys.platform != 'darwin':
        raise RuntimeError('macOS Keychain is available only on macOS')
    try:
        import keyring
    except ImportError as exc:
        raise RuntimeError('Missing macOS Keychain support. Run the Mac launcher setup again.') from exc
    provider = keyring.get_keyring()
    if not type(provider).__module__.startswith('keyring.backends.macOS'):
        raise RuntimeError('A macOS Keychain backend is required; refusing to save the pairing key elsewhere.')
    return keyring


def read_pairing_key() -> str:
    return _backend().get_password(SERVICE, ACCOUNT) or ''


def save_pairing_key(token: str) -> None:
    if len(token.strip()) < 35:
        raise ValueError('The pairing key is too short. Copy the complete value from WhatsApp Monitor.')
    _backend().set_password(SERVICE, ACCOUNT, token.strip())


def delete_pairing_key() -> None:
    kr = _backend()
    try:
        kr.delete_password(SERVICE, ACCOUNT)
    except kr.errors.PasswordDeleteError:
        pass
