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
          bottom: const TabBar(
            tabs: [Tab(text: 'Select'), Tab(text: 'Hidden')],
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
  bool _rs1 = false;
  bool _uq = false;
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

  Future<void> reload() => _load(reset: true);

  Future<void> _load({required bool reset}) async {
    // Filters off = list all visible members (API: no rs1/uq filter). Search still optional.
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
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: _FilterPill(
                        label: '₹1 invoice',
                        icon: Icons.currency_rupee,
                        selected: _rs1,
                        onTap: () {
                          setState(() => _rs1 = !_rs1);
                          reload();
                        },
                      ),
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: _FilterPill(
                        label: 'UQ series',
                        icon: Icons.tag,
                        selected: _uq,
                        onTap: () {
                          setState(() => _uq = !_uq);
                          reload();
                        },
                      ),
                    ),
                  ],
                ),
                Padding(
                  padding: const EdgeInsets.only(top: 6, left: 2),
                  child: Text(_filterSummary, style: muted),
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
      if (widget.hiddenMode) {
        return _message(Icons.visibility_outlined, 'Nothing hidden', 'Hidden members will be listed here.');
      }
      final searching = _search.text.trim().length >= 2;
      if (searching && (_rs1 || _uq)) {
        return _message(
          Icons.search_off,
          'Not in this filter',
          'No member with a ₹1 invoice or UQ reg no matches "${_search.text.trim()}".',
          actionLabel: 'Search all members',
          onAction: () {
            setState(() {
              _rs1 = false;
              _uq = false;
            });
            reload();
          },
        );
      }
      if (searching) {
        return _message(Icons.search_off, 'No matches', 'No visible member matches this search.');
      }
      if (_rs1 || _uq) {
        return _message(
          Icons.filter_alt_outlined,
          'Nothing in this filter',
          'No visible member has a ₹1 invoice or UQ reg no.',
          actionLabel: 'Show all members',
          onAction: () {
            setState(() {
              _rs1 = false;
              _uq = false;
            });
            reload();
          },
        );
      }
      return _message(Icons.people_outline, 'No members yet', 'Visible members will be listed here.');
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

  String get _filterSummary {
    if (_rs1 && _uq) return 'Showing members with a ₹1 invoice or a UQ reg no';
    if (_rs1) return 'Showing members with a ₹1 invoice';
    if (_uq) return 'Showing members with a UQ reg no';
    return 'Showing all visible members';
  }

  Widget _message(IconData icon, String title, String body, {String? actionLabel, VoidCallback? onAction}) {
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
        if (actionLabel != null && onAction != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(48, 18, 48, 0),
            child: OutlinedButton.icon(
              onPressed: onAction,
              icon: const Icon(Icons.manage_search),
              label: Text(actionLabel),
            ),
          ),
      ],
    );
  }
}

/// Large on/off toggle: solid accent + tick when on, white + dark label when off.
class _FilterPill extends StatelessWidget {
  const _FilterPill({
    required this.label,
    required this.icon,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final IconData icon;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final fg = selected ? scheme.onPrimary : const Color(0xFF2C3E50);
    return Semantics(
      button: true,
      toggled: selected,
      label: '$label filter',
      child: Material(
        color: selected ? scheme.primary : Colors.white,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(12),
          side: BorderSide(color: selected ? scheme.primary : const Color(0xFFCBD5E1), width: 1.5),
        ),
        child: InkWell(
          borderRadius: BorderRadius.circular(12),
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 48),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(selected ? Icons.check_circle : icon, size: 20, color: fg),
                  const SizedBox(width: 8),
                  Flexible(
                    child: Text(
                      label,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: fg, fontWeight: FontWeight.w600, fontSize: 15),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
