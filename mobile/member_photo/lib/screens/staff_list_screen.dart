import 'dart:async';

import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';
import '../widgets/member_photo_image.dart';
import 'staff_detail_screen.dart';

class StaffListPane extends StatefulWidget {
  const StaffListPane({super.key, required this.session});

  final SessionController session;

  @override
  State<StaffListPane> createState() => _StaffListPaneState();
}

class _StaffListPaneState extends State<StaffListPane> with WidgetsBindingObserver {
  final _controller = TextEditingController();
  final _focus = FocusNode();
  final _scroll = ScrollController();
  Timer? _debounce;

  List<StaffCard> _results = [];
  bool _loading = false;
  bool _loadingMore = false;
  String? _error;
  String _activeQ = '';
  int _page = 0;
  bool _hasMore = true;
  int _total = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _scroll.addListener(_onScroll);
    _load(reset: true);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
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
    }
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
    final previousResults = List<StaffCard>.from(_results);
    try {
      final page = await widget.session.api.listStaff(
        q: query,
        page: nextPage,
        pageSize: 25,
      );
      if (!mounted) return;
      if (query != _activeQ) return;

      final merged = reset ? page.results : [...previousResults, ...page.results];
      await MemberPhotoImage.evictStaleStaff(previousResults, merged);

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
        _error = 'Could not load staff. Check your connection.';
        _loading = false;
        _loadingMore = false;
        if (reset) _results = [];
      });
    }
  }

  Future<void> _openStaff(StaffCard s) async {
    final updated = await Navigator.of(context).push<StaffCard>(
      MaterialPageRoute(
        builder: (_) => StaffDetailScreen(
          session: widget.session,
          staffId: s.id,
          initial: s,
        ),
      ),
    );
    if (updated != null && mounted) {
      setState(() {
        final i = _results.indexWhere((x) => x.id == updated.id);
        if (i >= 0) {
          _results = List<StaffCard>.from(_results)..[i] = updated;
        }
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final q = _controller.text.trim();

    return Column(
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
              hintText: 'Search staff name, phone, or email',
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
                  : '$_total staff',
              style: theme.textTheme.labelMedium?.copyWith(
                color: const Color(0xFF64748B),
              ),
            ),
          ),
        if (_loading) const LinearProgressIndicator(minHeight: 2),
        Expanded(
          child: RefreshIndicator(
            onRefresh: () => _load(reset: true, q: _controller.text.trim()),
            child: _buildBody(theme, q),
          ),
        ),
      ],
    );
  }

  Widget _buildBody(ThemeData theme, String q) {
    if (_error != null && _results.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        children: [
          SizedBox(
            height: MediaQuery.sizeOf(context).height * 0.5,
            child: _StaffEmpty(
              icon: Icons.error_outline,
              title: 'Could not load staff',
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
            child: _StaffEmpty(
              icon: q.length >= 2 ? Icons.search_off : Icons.badge_outlined,
              title: q.length >= 2 ? 'No staff found' : 'No staff yet',
              body: q.length >= 2
                  ? 'Nothing matched “$q”. Try another name, phone, or email.'
                  : 'Staff will appear here once they are added on the desk app.',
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
        final s = _results[index];
        final initial = s.name.trim().isNotEmpty ? s.name.trim()[0].toUpperCase() : '?';
        final accent = theme.colorScheme.primary;
        return Material(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          child: InkWell(
            borderRadius: BorderRadius.circular(14),
            onTap: () => _openStaff(s),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: [
                  CircleAvatar(
                    radius: 28,
                    backgroundColor: accent.withValues(alpha: 0.12),
                    foregroundColor: accent,
                    child: s.photoUrl.isEmpty
                        ? Text(initial, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 20))
                        : ClipOval(
                            child: MemberPhotoImage(
                              photoUrl: s.photoUrl,
                              cacheKey: s.photoCacheKey,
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
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          s.name,
                          style: theme.textTheme.titleMedium?.copyWith(
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          [
                            if (s.role.isNotEmpty) s.role,
                            if (s.phone.isNotEmpty) s.phone,
                          ].join(' · '),
                          style: theme.textTheme.bodySmall?.copyWith(
                            color: const Color(0xFF64748B),
                          ),
                        ),
                        if (s.status.isNotEmpty) ...[
                          const SizedBox(height: 4),
                          Text(
                            s.status,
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

class _StaffEmpty extends StatelessWidget {
  const _StaffEmpty({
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
