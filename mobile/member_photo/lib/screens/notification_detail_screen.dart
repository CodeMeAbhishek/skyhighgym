import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';

class NotificationDetailScreen extends StatefulWidget {
  const NotificationDetailScreen({
    super.key,
    required this.session,
    required this.item,
  });

  final SessionController session;
  final OwnerNotificationItem item;

  @override
  State<NotificationDetailScreen> createState() => _NotificationDetailScreenState();
}

class _NotificationDetailScreenState extends State<NotificationDetailScreen> {
  late OwnerNotificationItem _item = widget.item;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    if (!_item.read) {
      _setRead(true);
    }
  }

  Future<void> _setRead(bool read) async {
    setState(() => _busy = true);
    try {
      if (read) {
        await widget.session.api.markNotificationRead(_item.id);
      } else {
        await widget.session.api.markNotificationUnread(_item.id);
      }
      if (!mounted) return;
      setState(() {
        _item = _item.copyWith(read: read);
        _busy = false;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } catch (_) {
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not update notification.')),
      );
    }
  }

  String _formatTime(String iso) {
    final parsed = DateTime.tryParse(iso);
    if (parsed == null) return iso;
    final local = parsed.toLocal();
    final dd = local.day.toString().padLeft(2, '0');
    final mm = local.month.toString().padLeft(2, '0');
    final hh = local.hour.toString().padLeft(2, '0');
    final min = local.minute.toString().padLeft(2, '0');
    return '$dd-$mm-${local.year} $hh:$min';
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) Navigator.of(context).pop(_item);
      },
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Notification'),
          leading: IconButton(
            tooltip: 'Back',
            icon: const Icon(Icons.arrow_back),
            onPressed: () => Navigator.of(context).pop(_item),
          ),
          actions: [
            TextButton(
              onPressed: _busy ? null : () => _setRead(!_item.read),
              style: TextButton.styleFrom(
                foregroundColor: theme.appBarTheme.foregroundColor ?? Colors.white,
              ),
              child: Text(_item.read ? 'Mark unread' : 'Mark read'),
            ),
          ],
        ),
        body: ListView(
          padding: const EdgeInsets.fromLTRB(20, 20, 20, 32),
          children: [
            Text(
              _item.title,
              style: theme.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                _metaChip(_item.read ? 'Read' : 'Unread'),
                if (_item.status.isNotEmpty) _metaChip(_item.status),
                if (_item.kind.isNotEmpty) _metaChip(_item.kind.toUpperCase()),
                if (_item.surface.isNotEmpty) _metaChip(_item.surface),
              ],
            ),
            const SizedBox(height: 16),
            Text(_formatTime(_item.createdAt), style: theme.textTheme.bodyMedium),
            const SizedBox(height: 20),
            Text(
              _item.kind == 'sms' ? 'Message' : 'Details',
              style: theme.textTheme.titleSmall,
            ),
            const SizedBox(height: 8),
            SelectableText(
              _smsOrDetailText(),
              style: theme.textTheme.bodyLarge,
            ),
            if (_item.otpLive && _item.otpCode.isNotEmpty) ...[
              const SizedBox(height: 28),
              Text('Verification code', style: theme.textTheme.titleSmall),
              const SizedBox(height: 8),
              Row(
                children: [
                  Text(
                    _item.otpCode,
                    style: theme.textTheme.displaySmall?.copyWith(
                      fontWeight: FontWeight.w700,
                      letterSpacing: 6,
                    ),
                  ),
                  const Spacer(),
                  TextButton.icon(
                    onPressed: () async {
                      await Clipboard.setData(ClipboardData(text: _item.otpCode));
                      if (context.mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(
                          const SnackBar(content: Text('Code copied')),
                        );
                      }
                    },
                    icon: const Icon(Icons.copy),
                    label: const Text('Copy'),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  String _smsOrDetailText() {
    if (_item.kind == 'sms' && _item.message.trim().isNotEmpty) {
      return _item.message;
    }
    if (_item.detail.trim().isNotEmpty) return _item.detail;
    return 'No extra detail.';
  }

  Widget _metaChip(String label) {
    return Chip(
      label: Text(label),
      visualDensity: VisualDensity.compact,
    );
  }
}
