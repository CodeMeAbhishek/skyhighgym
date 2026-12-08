import 'dart:async';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';
import 'account_screen.dart';
import 'member_detail_screen.dart';

class SearchScreen extends StatefulWidget {
  const SearchScreen({super.key, required this.session});

  final SessionController session;

  @override
  State<SearchScreen> createState() => _SearchScreenState();
}

class _SearchScreenState extends State<SearchScreen> {
  final _controller = TextEditingController();
  final _focus = FocusNode();
  Timer? _debounce;
  List<MemberCard> _results = [];
  bool _loading = false;
  String? _error;
  String _lastQ = '';

  @override
  void dispose() {
    _debounce?.cancel();
    _controller.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _onQueryChanged(String value) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 320), () {
      _runSearch(value.trim());
    });
  }

  Future<void> _runSearch(String q) async {
    if (q.length < 2) {
      setState(() {
        _results = [];
        _error = null;
        _lastQ = q;
        _loading = false;
      });
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
      _lastQ = q;
    });
    try {
      final list = await widget.session.api.searchMembers(q);
      if (!mounted || _lastQ != q) return;
      setState(() {
        _results = list;
        _loading = false;
      });
    } on ApiException catch (e) {
      if (!mounted || _lastQ != q) return;
      setState(() {
        _error = e.message;
        _results = [];
        _loading = false;
      });
    } catch (_) {
      if (!mounted || _lastQ != q) return;
      setState(() {
        _error = 'Search failed. Check your connection.';
        _results = [];
        _loading = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final brand = widget.session.brand;
    final theme = Theme.of(context);
    final q = _controller.text.trim();

    return Scaffold(
      appBar: AppBar(
        title: Text(brand.gymShortName.isNotEmpty ? brand.gymShortName : 'SHG'),
        actions: [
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
      ),
      body: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
            child: TextField(
              controller: _controller,
              focusNode: _focus,
              autofocus: true,
              textInputAction: TextInputAction.search,
              onChanged: _onQueryChanged,
              onSubmitted: (v) => _runSearch(v.trim()),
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
                          _onQueryChanged('');
                          _focus.requestFocus();
                        },
                      ),
              ),
            ),
          ),
          if (_loading)
            const LinearProgressIndicator(minHeight: 2),
          Expanded(
            child: _buildBody(theme, q),
          ),
        ],
      ),
    );
  }

  Widget _buildBody(ThemeData theme, String q) {
    if (_error != null) {
      return _EmptyState(
        icon: Icons.error_outline,
        title: 'Could not search',
        body: _error!,
      );
    }
    if (q.length < 2) {
      return const _EmptyState(
        icon: Icons.person_search_outlined,
        title: 'Find a member',
        body: 'Type at least 2 characters to search by name, phone, or registration number.',
      );
    }
    if (!_loading && _results.isEmpty) {
      return _EmptyState(
        icon: Icons.search_off,
        title: 'No members found',
        body: 'Nothing matched “$q”. Try another name, phone, or reg no.',
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
      itemCount: _results.length,
      separatorBuilder: (context, index) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        final m = _results[index];
        return Material(
          color: Colors.white,
          borderRadius: BorderRadius.circular(14),
          child: InkWell(
            borderRadius: BorderRadius.circular(14),
            onTap: () {
              Navigator.of(context).push(
                MaterialPageRoute(
                  builder: (_) => MemberDetailScreen(
                    session: widget.session,
                    memberId: m.id,
                    initial: m,
                  ),
                ),
              );
            },
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Row(
                children: [
                  _Avatar(url: m.photoUrl, name: m.name),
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
  const _Avatar({required this.url, required this.name});

  final String url;
  final String name;

  @override
  Widget build(BuildContext context) {
    final initial = name.trim().isNotEmpty ? name.trim()[0].toUpperCase() : '?';
    final accent = Theme.of(context).colorScheme.primary;
    return CircleAvatar(
      radius: 28,
      backgroundColor: accent.withValues(alpha: 0.12),
      foregroundColor: accent,
      backgroundImage: url.isNotEmpty ? CachedNetworkImageProvider(url) : null,
      child: url.isEmpty
          ? Text(initial, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 20))
          : null,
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
