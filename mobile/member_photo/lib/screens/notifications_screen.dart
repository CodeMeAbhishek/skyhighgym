import 'dart:async';

import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import '../notification_time.dart';
import '../session.dart';
import '../theme.dart';
import 'notification_detail_screen.dart';

class NotificationsScreen extends StatefulWidget {
  const NotificationsScreen({super.key, required this.session});

  final SessionController session;

  @override
  State<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends State<NotificationsScreen> {
  final _search = TextEditingController();
  final _scroll = ScrollController();
  Timer? _debounce;

  List<OwnerNotificationItem> _items = [];
  bool _loading = true;
  bool _loadingMore = false;
  String? _error;
  String _kind = '';
  String _status = '';
  bool _unreadOnly = false;
  String _query = '';
  int _page = 0;
  bool _hasMore = true;

  @override
  void initState() {
    super.initState();
    _scroll.addListener(_onScroll);
    _load(reset: true);
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _onScroll() {
    if (!_hasMore || _loading || _loadingMore) return;
    if (!_scroll.hasClients) return;
    if (_scroll.position.pixels >= _scroll.position.maxScrollExtent - 240) {
      _load(reset: false);
    }
  }

  Future<void> _load({required bool reset}) async {
    if (reset) {
      setState(() {
        _loading = true;
        _error = null;
        _page = 0;
        _hasMore = true;
      });
    } else {
      if (!_hasMore || _loadingMore) return;
      setState(() => _loadingMore = true);
    }
    final nextPage = reset ? 1 : _page + 1;
    try {
      final page = await widget.session.api.listNotifications(
        kind: _kind,
        status: _status,
        unread: _unreadOnly,
        q: _query,
        page: nextPage,
      );
      if (!mounted) return;
      setState(() {
        _items = reset ? page.results : [..._items, ...page.results];
        _page = page.page;
        _hasMore = page.hasMore;
        _loading = false;
        _loadingMore = false;
        _error = null;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.message;
        _loading = false;
        _loadingMore = false;
        if (reset) _items = [];
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Could not load notifications.';
        _loading = false;
        _loadingMore = false;
      });
    }
  }

  Future<void> _markAll() async {
    try {
      await widget.session.api.markAllNotificationsRead();
      if (!mounted) return;
      await _load(reset: true);
    } on ApiException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _openItem(OwnerNotificationItem item) async {
    final updated = await Navigator.of(context).push<OwnerNotificationItem>(
      MaterialPageRoute(
        builder: (_) => NotificationDetailScreen(
          session: widget.session,
          item: item,
        ),
      ),
    );
    if (!mounted) return;
    if (updated != null) {
      setState(() {
        _items = [
          for (final row in _items)
            if (row.id == updated.id) updated else row,
        ];
      });
    }
    await _load(reset: true);
  }

  Future<void> _toggleRead(OwnerNotificationItem item) async {
    try {
      if (item.read) {
        await widget.session.api.markNotificationUnread(item.id);
      } else {
        await widget.session.api.markNotificationRead(item.id);
      }
      if (!mounted) return;
      setState(() {
        _items = [
          for (final row in _items)
            if (row.id == item.id) row.copyWith(read: !item.read) else row,
        ];
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  Future<void> _onLongPress(OwnerNotificationItem item) async {
    final action = await showModalBottomSheet<String>(
      context: context,
      showDragHandle: true,
      builder: (context) {
        return SafeArea(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              ListTile(
                leading: Icon(item.read ? Icons.mark_email_unread_outlined : Icons.mark_email_read_outlined),
                title: Text(item.read ? 'Mark as unread' : 'Mark as read'),
                onTap: () => Navigator.of(context).pop('toggle'),
              ),
              ListTile(
                leading: const Icon(Icons.open_in_new),
                title: const Text('Open'),
                onTap: () => Navigator.of(context).pop('open'),
              ),
            ],
          ),
        );
      },
    );
    if (!mounted || action == null) return;
    if (action == 'toggle') {
      await _toggleRead(item);
    } else if (action == 'open') {
      await _openItem(item);
    }
  }

  String _dayLabel(String iso) {
    final parsed = DateTime.tryParse(iso)?.toLocal();
    if (parsed == null) return '';
    final now = DateTime.now();
    final today = DateTime(now.year, now.month, now.day);
    final day = DateTime(parsed.year, parsed.month, parsed.day);
    if (day == today) return 'Today';
    if (day == today.subtract(const Duration(days: 1))) return 'Yesterday';
    return formatNotificationStamp(iso).split(' ').first;
  }

  @override
  Widget build(BuildContext context) {
    final appBarFg = Theme.of(context).appBarTheme.foregroundColor ?? ShgColors.textLight;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notifications'),
        actions: [
          TextButton(
            onPressed: _items.isEmpty ? null : _markAll,
            style: TextButton.styleFrom(
              foregroundColor: appBarFg,
              disabledForegroundColor: appBarFg.withValues(alpha: 0.45),
            ),
            child: const Text('Mark all read'),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 12, 16, 8),
            child: TextField(
              controller: _search,
              decoration: const InputDecoration(
                hintText: 'Search notifications',
                prefixIcon: Icon(Icons.search),
              ),
              onChanged: (value) {
                _debounce?.cancel();
                _debounce = Timer(const Duration(milliseconds: 320), () {
                  _query = value.trim();
                  _load(reset: true);
                });
              },
            ),
          ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12),
            child: Row(
              children: [
                _chip('All', selected: _kind.isEmpty && !_unreadOnly, onTap: () {
                  setState(() {
                    _kind = '';
                    _status = '';
                    _unreadOnly = false;
                  });
                  _load(reset: true);
                }),
                _chip('Unread', selected: _unreadOnly, onTap: () {
                  setState(() => _unreadOnly = !_unreadOnly);
                  _load(reset: true);
                }),
                _chip('Login', selected: _kind == 'login', onTap: () {
                  setState(() {
                    _kind = _kind == 'login' ? '' : 'login';
                    _status = '';
                  });
                  _load(reset: true);
                }),
                _chip('OTP', selected: _kind == 'otp', onTap: () {
                  setState(() {
                    _kind = _kind == 'otp' ? '' : 'otp';
                    _status = '';
                  });
                  _load(reset: true);
                }),
                _chip('SMS', selected: _kind == 'sms', onTap: () {
                  setState(() {
                    _kind = _kind == 'sms' ? '' : 'sms';
                    _status = '';
                  });
                  _load(reset: true);
                }),
                if (_kind == 'sms') ...[
                  _chip('Sent', selected: _status == 'sent', onTap: () {
                    setState(() => _status = _status == 'sent' ? '' : 'sent');
                    _load(reset: true);
                  }),
                  _chip('Skipped', selected: _status == 'skipped', onTap: () {
                    setState(() => _status = _status == 'skipped' ? '' : 'skipped');
                    _load(reset: true);
                  }),
                  _chip('Failed', selected: _status == 'failed', onTap: () {
                    setState(() => _status = _status == 'failed' ? '' : 'failed');
                    _load(reset: true);
                  }),
                ],
              ],
            ),
          ),
          if (_loading) const LinearProgressIndicator(minHeight: 2),
          Expanded(child: _buildBody()),
        ],
      ),
    );
  }

  Widget _chip(String label, {required bool selected, required VoidCallback onTap}) {
    final accent = Theme.of(context).colorScheme.primary;
    final onAccent = Theme.of(context).colorScheme.onPrimary;
    return Padding(
      padding: const EdgeInsets.only(right: 8, bottom: 8),
      child: FilterChip(
        label: Text(
          label,
          style: TextStyle(
            color: selected ? onAccent : ShgColors.textDark,
            fontWeight: selected ? FontWeight.w700 : FontWeight.w600,
          ),
        ),
        selected: selected,
        showCheckmark: true,
        checkmarkColor: onAccent,
        selectedColor: accent,
        backgroundColor: Colors.white,
        side: BorderSide(color: selected ? accent : const Color(0xFF64748B)),
        onSelected: (_) => onTap(),
      ),
    );
  }

  Widget _buildBody() {
    if (_error != null && _items.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          const SizedBox(height: 80),
          Icon(Icons.error_outline, size: 40, color: Theme.of(context).colorScheme.error),
          const SizedBox(height: 12),
          Text(_error!, textAlign: TextAlign.center),
        ],
      );
    }
    if (!_loading && _items.isEmpty) {
      final filtered = _query.isNotEmpty || _kind.isNotEmpty || _status.isNotEmpty || _unreadOnly;
      return RefreshIndicator(
        onRefresh: () => _load(reset: true),
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            const SizedBox(height: 80),
            Icon(Icons.notifications_none, size: 40, color: Theme.of(context).colorScheme.primary),
            const SizedBox(height: 12),
            Text(
              filtered ? 'No matching notifications' : 'No notifications yet',
              textAlign: TextAlign.center,
              style: Theme.of(context).textTheme.titleMedium,
            ),
            const SizedBox(height: 6),
            Text(
              filtered
                  ? 'Try another filter or search.'
                  : 'Login alerts, verification codes, and SMS logs will appear here.',
              textAlign: TextAlign.center,
            ),
          ],
        ),
      );
    }

    return RefreshIndicator(
      onRefresh: () => _load(reset: true),
      child: ListView.builder(
        controller: _scroll,
        physics: const AlwaysScrollableScrollPhysics(),
        itemCount: _items.length + (_loadingMore ? 1 : 0),
        itemBuilder: (context, index) {
          if (index >= _items.length) {
            return const Padding(
              padding: EdgeInsets.all(16),
              child: Center(child: CircularProgressIndicator()),
            );
          }
          final item = _items[index];
          final day = _dayLabel(item.createdAt);
          final prevDay = index == 0 ? '' : _dayLabel(_items[index - 1].createdAt);
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (day.isNotEmpty && day != prevDay)
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 14, 16, 4),
                  child: Text(day, style: Theme.of(context).textTheme.labelLarge),
                ),
              _NotificationPreview(
                item: item,
                icon: _iconFor(item),
                onTap: () => _openItem(item),
                onLongPress: () => _onLongPress(item),
              ),
            ],
          );
        },
      ),
    );
  }

  IconData _iconFor(OwnerNotificationItem item) {
    switch (item.kind) {
      case 'login':
        return Icons.login;
      case 'otp':
        return Icons.pin_outlined;
      case 'sms':
        return Icons.sms_outlined;
      default:
        return Icons.notifications_outlined;
    }
  }
}

class _NotificationPreview extends StatelessWidget {
  const _NotificationPreview({
    required this.item,
    required this.icon,
    required this.onTap,
    required this.onLongPress,
  });

  final OwnerNotificationItem item;
  final IconData icon;
  final VoidCallback onTap;
  final VoidCallback onLongPress;

  String get _preview {
    return [
      if (!item.read) 'Unread',
      item.status,
      if (item.kind == 'sms' && item.message.trim().isNotEmpty)
        item.message
      else
        item.detail,
    ].where((part) => part.trim().isNotEmpty).join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final sentAt = formatNotificationClock(item.createdAt);
    return Material(
      color: Colors.white,
      child: InkWell(
        key: ValueKey(item.id),
        onTap: onTap,
        onLongPress: onLongPress,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 12, 16, 10),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, color: theme.colorScheme.primary),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Text(
                            item.title,
                            style: TextStyle(
                              fontWeight: item.read ? FontWeight.w500 : FontWeight.w700,
                            ),
                          ),
                        ),
                        if (!item.read)
                          Padding(
                            padding: const EdgeInsets.only(left: 8, top: 6),
                            child: Semantics(
                              label: 'Unread',
                              child: Icon(
                                Icons.circle,
                                size: 10,
                                color: theme.colorScheme.primary,
                              ),
                            ),
                          ),
                      ],
                    ),
                    if (_preview.isNotEmpty) ...[
                      const SizedBox(height: 4),
                      Text(
                        _preview,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: theme.textTheme.bodyMedium,
                      ),
                    ],
                    const SizedBox(height: 6),
                    Align(
                      alignment: Alignment.centerRight,
                      child: Semantics(
                        label: 'Sent at $sentAt',
                        child: Text(
                          sentAt,
                          key: ValueKey('notification-time-${item.id}'),
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: const Color(0xFF475569),
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
