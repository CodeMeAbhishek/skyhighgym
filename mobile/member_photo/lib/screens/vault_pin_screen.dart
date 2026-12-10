import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';
import 'vault_screen.dart';

/// Owner-only PIN gate. First visit sets the PIN (entered twice).
class VaultPinScreen extends StatefulWidget {
  const VaultPinScreen({super.key, required this.session});

  final SessionController session;

  @override
  State<VaultPinScreen> createState() => _VaultPinScreenState();
}

class _VaultPinScreenState extends State<VaultPinScreen> {
  final _pin = TextEditingController();
  final _confirm = TextEditingController();
  VaultStatus? _status;
  bool _loading = true;
  bool _busy = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadStatus();
  }

  @override
  void dispose() {
    _pin.dispose();
    _confirm.dispose();
    super.dispose();
  }

  Future<void> _loadStatus() async {
    try {
      final s = await widget.session.api.vaultStatus();
      if (!mounted) return;
      setState(() {
        _status = s;
        _loading = false;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.statusCode == 404) {
        Navigator.of(context).pop();
        return;
      }
      setState(() {
        _error = e.message;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Could not reach the server. Check your connection.';
        _loading = false;
      });
    }
  }

  bool get _settingPin => _status != null && !_status!.pinSet;

  bool get _lockedOut {
    final until = _status?.lockedUntil;
    return until != null && until.isAfter(DateTime.now());
  }

  Future<void> _submit() async {
    final pin = _pin.text.trim();
    if (!RegExp(r'^\d{4,6}$').hasMatch(pin)) {
      setState(() => _error = 'PIN must be 4 to 6 digits.');
      return;
    }
    if (_settingPin && pin != _confirm.text.trim()) {
      setState(() => _error = 'The two PINs do not match.');
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      if (_settingPin) {
        await widget.session.api.vaultSetPin(pin);
      } else {
        await widget.session.api.vaultUnlock(pin);
      }
      if (!mounted) return;
      Navigator.of(context).pushReplacement(
        MaterialPageRoute(builder: (_) => VaultScreen(session: widget.session)),
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      _pin.clear();
      setState(() {
        _busy = false;
        _error = e.message;
      });
      if (e.statusCode == 429) _loadStatus();
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _error = 'Could not reach the server. Check your connection.';
      });
    }
  }

  String _fmtTime(DateTime t) {
    final h = t.hour.toString().padLeft(2, '0');
    final m = t.minute.toString().padLeft(2, '0');
    return '$h:$m';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Private')),
      body: SafeArea(
        child: _loading
            ? const Center(child: CircularProgressIndicator(strokeWidth: 2))
            : Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 380),
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.fromLTRB(24, 40, 24, 24),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Icon(Icons.lock_outline, size: 44, color: theme.colorScheme.primary),
                        const SizedBox(height: 16),
                        Text(
                          _settingPin ? 'Create a vault PIN' : 'Enter vault PIN',
                          textAlign: TextAlign.center,
                          style: theme.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 8),
                        Text(
                          _settingPin
                              ? 'Choose 4 to 6 digits. This PIN is only for your account and separate from your login password.'
                              : 'The vault locks again after 10 minutes or when you leave the app.',
                          textAlign: TextAlign.center,
                          style: theme.textTheme.bodyMedium?.copyWith(color: const Color(0xFF64748B)),
                        ),
                        const SizedBox(height: 28),
                        if (_lockedOut)
                          Text(
                            'Too many wrong PINs. Try again after ${_fmtTime(_status!.lockedUntil!)}.',
                            textAlign: TextAlign.center,
                            style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.error),
                          )
                        else ...[
                          _pinField(_pin, _settingPin ? 'New PIN' : 'PIN', autofocus: true),
                          if (_settingPin) ...[
                            const SizedBox(height: 14),
                            _pinField(_confirm, 'Confirm PIN'),
                          ],
                          if (_error != null) ...[
                            const SizedBox(height: 12),
                            Text(
                              _error!,
                              textAlign: TextAlign.center,
                              style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.error),
                            ),
                          ],
                          const SizedBox(height: 24),
                          FilledButton(
                            onPressed: _busy ? null : _submit,
                            child: _busy
                                ? const SizedBox(
                                    height: 22,
                                    width: 22,
                                    child: CircularProgressIndicator(strokeWidth: 2),
                                  )
                                : Text(_settingPin ? 'Save PIN' : 'Unlock'),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
      ),
    );
  }

  Widget _pinField(TextEditingController c, String label, {bool autofocus = false}) {
    return TextField(
      controller: c,
      autofocus: autofocus,
      obscureText: true,
      keyboardType: TextInputType.number,
      inputFormatters: [FilteringTextInputFormatter.digitsOnly, LengthLimitingTextInputFormatter(6)],
      textAlign: TextAlign.center,
      style: const TextStyle(fontSize: 22, letterSpacing: 8),
      decoration: InputDecoration(labelText: label),
      onSubmitted: (_) => _submit(),
    );
  }
}
