import 'dart:async';

import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';

/// Owner vault: hide members (Rs 1 invoice / UQ series filters) and unhide them.
class VaultScreen extends StatefulWidget {
  const VaultScreen({super.key, required this.session});

  final SessionController session;

  @override
  State<VaultScreen> createState() => _VaultScreenState();
}

class _VaultScreenState extends State<VaultScreen> with WidgetsBindingObserver {
  static const _autoLockAfter = Duration(minutes: 10);
  Timer? _autoLock;
  bool _closing = false;
  final _hiddenKey = GlobalKey<_VaultListState>();
  final _selectKey = GlobalKey<_VaultListState>();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _autoLock = Timer(_autoLockAfter, _lockAndClose);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _autoLock?.cancel();
    widget.session.api.vaultLock();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden) {
      _lockAndClose();
    }
  }

  void _lockAndClose() {
    if (_closing || !mounted) return;
    _closing = true;
    widget.session.api.vaultLock();
    Navigator.of(context).maybePop();
  }

  void _onChanged() {
    _selectKey.currentState?.reload();
    _hiddenKey.currentState?.reload();
  }

  @override
  Widget build(BuildContext context) {
    final onAccent = Theme.of(context).colorScheme.onPrimary;
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('Private'),
          actions: [
            IconButton(
              tooltip: 'Lock',
              icon: const Icon(Icons.lock_outline),
              onPressed: _lockAndClose,
            ),
          ],
          bottom: TabBar(
            labelColor: onAccent,
            unselectedLabelColor: onAccent.withValues(alpha: 0.7),
            indicatorColor: onAccent,
            tabs: const [Tab(text: 'Select'), Tab(text: 'Hidden')],
          ),
        ),
        body: TabBarView(
          children: [
            _VaultList(
              key: _selectKey,
              session: widget.session,
              hiddenMode: false,
              onChanged: _onChanged,
              onLocked: _lockAndClose,
            ),
            _VaultList(
              key: _hiddenKey,
              session: widget.session,
              hiddenMode: true,
              onChanged: _onChanged,
              onLocked: _lockAndClose,
            ),
          ],
        ),
      ),
    );
  }
}

class _VaultList extends StatefulWidget {
  const _VaultList({
    super.key,
    required this.session,
    required this.hiddenMode,
    required this.onChanged,
    required this.onLocked,
  });

  final SessionController session;
  final bool hiddenMode;
  final VoidCallback onChanged;
  final VoidCallback onLocked;

  @override
  State<_VaultList> createState() => _VaultListState();
}

class _VaultListState extends State<_VaultList> with AutomaticKeepAliveClientMixin {
  final _search = TextEditingController();
  Timer? _debounce;
  bool _rs1 = true;
  bool _uq = true;
  List<VaultMember> _rows = [];
  int _total = 0;
  int _page = 0;
  bool _hasMore = false;
  bool _loading = false;
  bool _busy = false;
  String? _error;
  final Set<int> _picked = {};
  bool _allMatching = false;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    reload();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _search.dispose();
    super.dispose();
  }

  bool get _filtersOff => !widget.hiddenMode && !_rs1 && !_uq;

  Future<void> reload() => _load(reset: true);

  Future<void> _load({required bool reset}) async {
    if (_filtersOff && _search.text.trim().length < 2) {
      setState(() {
        _rows = [];
        _total = 0;
        _hasMore = false;
        _picked.clear();
        _allMatching = false;
        _error = null;
      });
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
      if (reset) {
        _picked.clear();
        _allMatching = false;
      }
    });
    final next = reset ? 1 : _page + 1;
    try {
      final api = widget.session.api;
      final q = _search.text.trim();
      final page = widget.hiddenMode
          ? await api.vaultHidden(q: q, page: next)
          : await api.vaultCandidates(rs1: _rs1, uq: _uq, q: q, page: next);
      if (!mounted) return;
      setState(() {
        _rows = reset ? page.results : [..._rows, ...page.results];
        _total = page.total;
        _page = page.page;
        _hasMore = page.hasMore;
        _loading = false;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.statusCode == 403 || e.statusCode == 404) {
        widget.onLocked();
        return;
      }
      setState(() {
        _loading = false;
        _error = e.message;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = 'Could not reach the server. Check your connection.';
      });
    }
  }

  void _onSearch(String _) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 320), reload);
  }

  int get _selectedCount => _allMatching ? _total : _picked.length;

  void _toggleAll(bool? value) {
    setState(() {
      _allMatching = value == true;
      _picked.clear();
    });
  }

  void _toggleOne(VaultMember m) {
    setState(() {
      if (_allMatching) {
        _allMatching = false;
        _picked
          ..clear()
          ..addAll(_rows.map((r) => r.id));
      }
      if (!_picked.remove(m.id)) _picked.add(m.id);
    });
  }

  Future<void> _apply() async {
    final count = _selectedCount;
    if (count == 0) return;
    final verb = widget.hiddenMode ? 'Unhide' : 'Hide';
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('$verb $count member${count == 1 ? '' : 's'}?'),
        content: Text(
          widget.hiddenMode
              ? 'They will show again in the desk app, reports and this app right away.'
              : 'They disappear right away from the desk app, payments, reports, exports and '
                  'this app. Door access and punches keep working.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx, false), child: const Text('Cancel')),
          TextButton(onPressed: () => Navigator.pop(ctx, true), child: Text(verb)),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => _busy = true);
    try {
      final api = widget.session.api;
      final q = _search.text.trim();
      final ids = _picked.toList();
      final done = widget.hiddenMode
          ? await api.vaultUnhide(ids: ids, selectAll: _allMatching, q: q)
          : await api.vaultHide(ids: ids, selectAll: _allMatching, rs1: _rs1, uq: _uq, q: q);
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('${widget.hiddenMode ? 'Unhidden' : 'Hidden'}: $done')),
      );
      widget.onChanged();
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _busy = false);
      if (e.statusCode == 403 || e.statusCode == 404) {
        widget.onLocked();
        return;
      }
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    } catch (_) {
      if (!mounted) return;
      setState(() => _busy = false);
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not reach the server. Check your connection.')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final theme = Theme.of(context);
    final muted = theme.textTheme.labelMedium?.copyWith(color: const Color(0xFF64748B));
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 14, 16, 6),
          child: TextField(
            controller: _search,
            onChanged: _onSearch,
            textInputAction: TextInputAction.search,
            decoration: const InputDecoration(
              hintText: 'Search name, phone, or reg no',
              prefixIcon: Icon(Icons.search),
            ),
          ),
        ),
        if (!widget.hiddenMode)
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Wrap(
              spacing: 8,
              children: [
                FilterChip(
                  label: const Text('₹1 invoice'),
                  selected: _rs1,
                  onSelected: (v) {
                    setState(() => _rs1 = v);
                    reload();
                  },
                ),
                FilterChip(
                  label: const Text('UQ series'),
                  selected: _uq,
                  onSelected: (v) {
                    setState(() => _uq = v);
                    reload();
                  },
                ),
              ],
            ),
          ),
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 2, 16, 0),
          child: Row(
            children: [
              Checkbox(
                value: _allMatching,
                onChanged: _total == 0 ? null : _toggleAll,
              ),
              Expanded(
                child: Text(
                  _allMatching ? 'All $_total selected' : '$_total member${_total == 1 ? '' : 's'}',
                  style: muted,
                ),
              ),
              if (_picked.isNotEmpty && !_allMatching) Text('${_picked.length} picked', style: muted),
            ],
          ),
        ),
        if (_loading) const LinearProgressIndicator(minHeight: 2),
        Expanded(child: _buildList(theme, muted)),
        SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: FilledButton(
              onPressed: (_busy || _selectedCount == 0) ? null : _apply,
              child: _busy
                  ? const SizedBox(height: 22, width: 22, child: CircularProgressIndicator(strokeWidth: 2))
                  : Text(
                      '${widget.hiddenMode ? 'Unhide' : 'Hide'}'
                      '${_selectedCount > 0 ? ' ($_selectedCount)' : ''}',
                    ),
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildList(ThemeData theme, TextStyle? muted) {
    if (_error != null && _rows.isEmpty) {
      return _message(Icons.error_outline, 'Could not load', _error!);
    }
    if (!_loading && _rows.isEmpty) {
      if (_filtersOff) {
        return _message(Icons.filter_alt_outlined, 'Pick a filter',
            'Turn on ₹1 invoice or UQ series, or search for a member.');
      }
      return widget.hiddenMode
          ? _message(Icons.visibility_outlined, 'Nothing hidden', 'Hidden members will be listed here.')
          : _message(Icons.search_off, 'No matches', 'No visible members match these filters.');
    }
    return ListView.builder(
      itemCount: _rows.length + (_hasMore ? 1 : 0),
      itemBuilder: (context, i) {
        if (i >= _rows.length) {
          return Padding(
            padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 16),
            child: OutlinedButton(
              onPressed: _loading ? null : () => _load(reset: false),
              child: const Text('Load more'),
            ),
          );
        }
        final m = _rows[i];
        final checked = _allMatching || _picked.contains(m.id);
        final tags = [
          if (m.regNo.isNotEmpty) m.regNo,
          if (m.phone.isNotEmpty) m.phone,
          if (m.rs1Invoices > 0) '₹1 × ${m.rs1Invoices}',
        ].join(' · ');
        return CheckboxListTile(
          value: checked,
          onChanged: (_) => _toggleOne(m),
          controlAffinity: ListTileControlAffinity.leading,
          title: Text(m.name, style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text(tags, style: muted),
        );
      },
    );
  }

  Widget _message(IconData icon, String title, String body) {
    final theme = Theme.of(context);
    return ListView(
      children: [
        const SizedBox(height: 48),
        Icon(icon, size: 44, color: const Color(0xFF94A3B8)),
        const SizedBox(height: 12),
        Text(title,
            textAlign: TextAlign.center,
            style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600)),
        const SizedBox(height: 6),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 32),
          child: Text(body,
              textAlign: TextAlign.center,
              style: theme.textTheme.bodyMedium?.copyWith(color: const Color(0xFF64748B))),
        ),
      ],
    );
  }
}
