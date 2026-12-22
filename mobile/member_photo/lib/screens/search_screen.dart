import 'dart:async';

import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import '../owner_alerts.dart';
import '../session.dart';
import '../widgets/member_photo_image.dart';
import '../widgets/shg_logo.dart';
import 'account_screen.dart';
import 'member_detail_screen.dart';
import 'notifications_screen.dart';
import 'staff_list_screen.dart';
import 'vault_pin_screen.dart';

class SearchScreen extends StatefulWidget {
  const SearchScreen({super.key, required this.session});

  final SessionController session;

  @override
  State<SearchScreen> createState() => _SearchScreenState();
}

class _SearchScreenState extends State<SearchScreen> with WidgetsBindingObserver {
  final _controller = TextEditingController();
  final _focus = FocusNode();
  final _scroll = ScrollController();
  Timer? _debounce;

  List<MemberCard> _results = [];
  bool _loading = false;
  bool _loadingMore = false;
  String? _error;
  String _activeQ = '';
  int _page = 0;
  bool _hasMore = true;
  int _total = 0;
  final List<DateTime> _titleTaps = [];
  Timer? _notifyPoll;
  int _unreadCount = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _scroll.addListener(_onScroll);
    _load(reset: true);
    _refreshUnread();
    _notifyPoll = Timer.periodic(const Duration(seconds: 30), (_) => _refreshUnread());
    if (widget.session.canViewNotifications) {
      OwnerAlerts.requestPermission();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _notifyPoll?.cancel();
    _debounce?.cancel();
    _controller.dispose();
    _focus.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      _load(reset: true, q: _controller.text.trim());
      _refreshUnread();
    }
  }

  Future<void> _refreshUnread() async {
    if (!widget.session.canViewNotifications) return;
    try {
      final count = await widget.session.api.notificationUnreadCount();
      if (!mounted) return;
      setState(() => _unreadCount = count);
      await OwnerAlerts.syncUnread(widget.session.api);
    } catch (_) {}
  }

  void _onScroll() {
    if (!_hasMore || _loading || _loadingMore) return;
    if (!_scroll.hasClients) return;
    final pos = _scroll.position;
    if (pos.pixels >= pos.maxScrollExtent - 240) {
      _load(reset: false);
    }
  }

  void _onQueryChanged(String value) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 320), () {
      _load(reset: true, q: value.trim());
    });
  }

  Future<void> _load({required bool reset, String? q}) async {
    final query = q ?? _activeQ;
    if (reset) {
      setState(() {
        _loading = true;
        _error = null;
        _activeQ = query;
        _page = 0;
        _hasMore = true;
        _results = [];
      });
    } else {
      if (!_hasMore || _loadingMore) return;
      setState(() => _loadingMore = true);
    }

    final nextPage = reset ? 1 : _page + 1;
    final previousResults = List<MemberCard>.from(_results);
    try {
      final page = await widget.session.api.listMembers(
        q: query,
        page: nextPage,
        pageSize: 25,
      );
      if (!mounted) return;
      if (query != _activeQ) return;

      final merged = reset ? page.results : [...previousResults, ...page.results];
      await MemberPhotoImage.evictStale(previousResults, merged);

      setState(() {
        _page = page.page;
        _hasMore = page.hasMore;
        _total = page.total;
        _results = merged;
        _loading = false;
        _loadingMore = false;
        _error = null;
      });
    } on ApiException catch (e) {
      if (!mounted || query != _activeQ) return;
      setState(() {
        _error = e.message;
        _loading = false;
        _loadingMore = false;
        if (reset) _results = [];
      });
    } catch (_) {
      if (!mounted || query != _activeQ) return;
      setState(() {
        _error = 'Could not load members. Check your connection.';
        _loading = false;
        _loadingMore = false;
        if (reset) _results = [];
      });
    }
  }

  Future<void> _openMember(MemberCard m) async {
    final updated = await Navigator.of(context).push<MemberCard>(
      MaterialPageRoute(
        builder: (_) => MemberDetailScreen(
          session: widget.session,
          memberId: m.id,
          initial: m,
        ),
      ),
    );
    if (updated != null && mounted) {
      setState(() {
        final i = _results.indexWhere((x) => x.id == updated.id);
        if (i >= 0) {
          _results = List<MemberCard>.from(_results)..[i] = updated;
        }
      });
    }
  }

  void _onTitleTap() {
    final now = DateTime.now();
    _titleTaps
      ..add(now)
      ..removeWhere((t) => now.difference(t) > const Duration(seconds: 3));
    if (_titleTaps.length < 5) return;
    _titleTaps.clear();
    Navigator.of(context)
        .push(MaterialPageRoute(builder: (_) => VaultPinScreen(session: widget.session)))
        .then((_) {
      if (mounted) _load(reset: true, q: _controller.text.trim());
    });
  }

  @override
  Widget build(BuildContext context) {
    final brand = widget.session.brand;
    final theme = Theme.of(context);
    final q = _controller.text.trim();
    final titleText = Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        ShgLogo(brand: brand),
        const SizedBox(width: 10),
        Flexible(
          child: Text(
            brand.gymShortName.isNotEmpty ? brand.gymShortName : 'SHG',
            overflow: TextOverflow.ellipsis,
          ),
        ),
      ],
    );

    final membersPane = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
            child: TextField(
              controller: _controller,
              focusNode: _focus,
              textInputAction: TextInputAction.search,
              onChanged: _onQueryChanged,
              onSubmitted: (v) => _load(reset: true, q: v.trim()),
              decoration: InputDecoration(
                hintText: 'Search name, phone, or reg no',
                prefixIcon: const Icon(Icons.search),
                suffixIcon: q.isEmpty
                    ? null
                    : IconButton(
                        tooltip: 'Clear',
                        icon: const Icon(Icons.clear),
                        onPressed: () {
                          _controller.clear();
                          _load(reset: true, q: '');
                          _focus.requestFocus();
                        },
                      ),
              ),
            ),
          ),
          if (_total > 0 && !_loading)
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 0, 20, 4),
              child: Text(
                q.length >= 2
                    ? '$_total match${_total == 1 ? '' : 'es'}'
                    : '$_total members',
                style: theme.textTheme.labelMedium?.copyWith(
                  color: const Color(0xFF64748B),
                ),
              ),
            ),
          if (_loading)
            const LinearProgressIndicator(minHeight: 2),
          Expanded(
            child: RefreshIndicator(
              onRefresh: () => _load(reset: true, q: _controller.text.trim()),
              child: _buildBody(theme, q),
            ),
          ),
        ],
    );

    final showStaff = widget.session.isLoggedIn;
    final scaffold = Scaffold(
      appBar: AppBar(
        title: widget.session.canOpenVault
            ? GestureDetector(
                behavior: HitTestBehavior.opaque,
                onTap: _onTitleTap,
                child: titleText,
              )
            : titleText,
        actions: [
          if (widget.session.canViewNotifications)
            IconButton(
              tooltip: _unreadCount > 0
                  ? 'Notifications, $_unreadCount unread'
                  : 'Notifications',
              onPressed: () async {
                await Navigator.of(context).push(
                  MaterialPageRoute(
                    builder: (_) => NotificationsScreen(session: widget.session),
                  ),
                );
                _refreshUnread();
              },
              icon: Badge(
                isLabelVisible: _unreadCount > 0,
                label: Text(_unreadCount > 9 ? '9+' : '$_unreadCount'),
                child: const Icon(Icons.notifications_outlined),
              ),
            ),
          IconButton(
            tooltip: 'Account',
            icon: const Icon(Icons.person_outline),
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute(
                  builder: (_) => AccountScreen(session: widget.session),
                ),
              );
            },
          ),
        ],
        bottom: showStaff
            ? const TabBar(
                tabs: [
                  Tab(text: 'Members'),
                  Tab(text: 'Staff'),
                ],
              )
            : null,
      ),
      body: showStaff
          ? TabBarView(
              children: [
                membersPane,
                StaffListPane(session: widget.session),
              ],
            )
          : membersPane,
    );
    if (!showStaff) return scaffold;
    return DefaultTabController(length: 2, child: scaffold);
  }

  Widget _buildBody(ThemeData theme, String q) {
    if (_error != null && _results.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          SizedBox(
            height: MediaQuery.sizeOf(context).height * 0.5,
            child: _EmptyState(
              icon: Icons.error_outline,
              title: 'Could not load members',
              body: _error!,
            ),
          ),
        ],
      );
    }
    if (!_loading && _results.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          SizedBox(
            height: MediaQuery.sizeOf(context).height * 0.5,
            child: _EmptyState(
              icon: q.length >= 2 ? Icons.search_off : Icons.people_outline,
              title: q.length >= 2 ? 'No members found' : 'No members yet',
              body: q.length >= 2
                  ? 'Nothing matched “$q”. Try another name, phone, or reg no.'
                  : 'Members will appear here once they are added on the desk app.',
            ),
          ),
        ],
      );
    }

    return ListView.separated(
      controller: _scroll,
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
      itemCount: _results.length + (_hasMore || _loadingMore ? 1 : 0),
      separatorBuilder: (context, index) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        if (index >= _results.length) {
          return const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: Center(child: CircularProgressIndicator(strokeWidth: 2)),
          );
        }
        final m = _results[index];
        return Material(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          child: InkWell(
            borderRadius: BorderRadius.circular(14),
            onTap: () => _openMember(m),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: [
                  _Avatar(member: m),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          m.name,
                          style: theme.textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          [
                            if (m.regNo.isNotEmpty) m.regNo,
                            if (m.phone.isNotEmpty) m.phone,
                          ].join(' · '),
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: const Color(0xFF64748B),
                          ),
                        ),
                        if (m.status.isNotEmpty || m.packageName.isNotEmpty) ...[
                          const SizedBox(height: 4),
                          Text(
                            [
                              if (m.packageName.isNotEmpty) m.packageName,
                              if (m.status.isNotEmpty) m.status,
                            ].join(' · '),
                            style: theme.textTheme.labelMedium?.copyWith(
                              color: theme.colorScheme.primary,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const Icon(Icons.chevron_right, color: Color(0xFF94A3B8)),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}

class _Avatar extends StatelessWidget {
  const _Avatar({required this.member});

  final MemberCard member;

  @override
  Widget build(BuildContext context) {
    final name = member.name;
    final url = member.photoUrl;
    final initial = name.trim().isNotEmpty ? name.trim()[0].toUpperCase() : '?';
    final accent = Theme.of(context).colorScheme.primary;
    return CircleAvatar(
      radius: 28,
      backgroundColor: accent.withValues(alpha: 0.12),
      foregroundColor: accent,
      child: url.isEmpty
          ? Text(initial, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 20))
          : ClipOval(
              child: MemberPhotoImage(
                member: member,
                width: 56,
                height: 56,
                placeholder: Center(
                  child: Text(initial, style: TextStyle(color: accent, fontWeight: FontWeight.w700)),
                ),
                error: Text(
                  initial,
                  style: TextStyle(color: accent, fontWeight: FontWeight.w700, fontSize: 20),
                ),
              ),
            ),
    );
  }
}

class _EmptyState extends StatelessWidget {
  const _EmptyState({
    required this.icon,
    required this.title,
    required this.body,
  });

  final IconData icon;
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(32),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 48, color: const Color(0xFF94A3B8)),
            const SizedBox(height: 16),
            Text(
              title,
              textAlign: TextAlign.center,
              style: theme.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 8),
            Text(
              body,
              textAlign: TextAlign.center,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: const Color(0xFF64748B),
                height: 1.4,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
