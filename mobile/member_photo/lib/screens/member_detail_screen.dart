import 'dart:io';

import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';
import 'confirm_upload_screen.dart';

class MemberDetailScreen extends StatefulWidget {
  const MemberDetailScreen({
    super.key,
    required this.session,
    required this.memberId,
    this.initial,
  });

  final SessionController session;
  final int memberId;
  final MemberCard? initial;

  @override
  State<MemberDetailScreen> createState() => _MemberDetailScreenState();
}

class _MemberDetailScreenState extends State<MemberDetailScreen> {
  MemberCard? _member;
  bool _loading = true;
  String? _error;
  final _picker = ImagePicker();

  @override
  void initState() {
    super.initState();
    _member = widget.initial;
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = widget.initial == null;
      _error = null;
    });
    try {
      final m = await widget.session.api.memberDetail(widget.memberId);
      if (!mounted) return;
      setState(() {
        _member = m;
        _loading = false;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.message;
        _loading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _error = 'Could not load member.';
        _loading = false;
      });
    }
  }

  Future<void> _pick(ImageSource source) async {
    final user = widget.session.user;
    if (user != null && !user.canEditMemberPhoto) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('You do not have permission to update member photos.')),
      );
      return;
    }
    if (!widget.session.photosEnabled) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Member photos are not enabled on the server.')),
      );
      return;
    }

    final file = await _picker.pickImage(
      source: source,
      maxWidth: 1600,
      maxHeight: 1600,
      imageQuality: 90,
      preferredCameraDevice: CameraDevice.front,
    );
    if (file == null || !mounted || _member == null) return;

    final result = await Navigator.of(context).push<PhotoUploadResult>(
      MaterialPageRoute(
        builder: (_) => ConfirmUploadScreen(
          session: widget.session,
          member: _member!,
          imageFile: File(file.path),
        ),
      ),
    );
    if (result != null && result.ok && mounted) {
      setState(() {
        _member = _member!.copyWith(
          photoUrl: result.photoUrl.isNotEmpty ? result.photoUrl : _member!.photoUrl,
          hasPhoto: true,
        );
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final m = _member;

    return Scaffold(
      appBar: AppBar(title: Text(m?.name ?? 'Member')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : _error != null && m == null
              ? Center(child: Text(_error!))
              : RefreshIndicator(
                  onRefresh: _load,
                  child: ListView(
                    padding: const EdgeInsets.all(16),
                    children: [
                      Center(
                        child: CircleAvatar(
                          radius: 72,
                          backgroundColor: theme.colorScheme.primary.withValues(alpha: 0.12),
                          backgroundImage: (m?.photoUrl.isNotEmpty == true)
                              ? CachedNetworkImageProvider(m!.photoUrl)
                              : null,
                          child: (m?.photoUrl.isNotEmpty != true)
                              ? Icon(Icons.person, size: 64, color: theme.colorScheme.primary)
                              : null,
                        ),
                      ),
                      const SizedBox(height: 20),
                      Text(
                        m?.name ?? '',
                        textAlign: TextAlign.center,
                        style: theme.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        [
                          if (m?.regNo.isNotEmpty == true) m!.regNo,
                          if (m?.phone.isNotEmpty == true) m!.phone,
                        ].join(' · '),
                        textAlign: TextAlign.center,
                        style: theme.textTheme.bodyMedium?.copyWith(color: const Color(0xFF64748B)),
                      ),
                      if (m?.packageName.isNotEmpty == true || m?.status.isNotEmpty == true) ...[
                        const SizedBox(height: 8),
                        Text(
                          [
                            if (m?.packageName.isNotEmpty == true) m!.packageName,
                            if (m?.status.isNotEmpty == true) m!.status,
                          ].join(' · '),
                          textAlign: TextAlign.center,
                          style: theme.textTheme.labelLarge?.copyWith(
                            color: theme.colorScheme.primary,
                          ),
                        ),
                      ],
                      const SizedBox(height: 28),
                      Card(
                        child: Padding(
                          padding: const EdgeInsets.all(16),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                'Photo tips',
                                style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600),
                              ),
                              const SizedBox(height: 8),
                              Text(
                                'Center the face, use even light, and avoid hats or sunglasses. '
                                'This updates the profile photo and the portrait on the door reader screen.',
                                style: theme.textTheme.bodyMedium?.copyWith(
                                  color: const Color(0xFF475569),
                                  height: 1.4,
                                ),
                              ),
                              const SizedBox(height: 12),
                              Text(
                                'Face unlock still needs one scan at either door — a phone photo cannot enroll biometric access.',
                                style: theme.textTheme.bodySmall?.copyWith(
                                  color: const Color(0xFF64748B),
                                  height: 1.35,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 20),
                      FilledButton.icon(
                        onPressed: () => _pick(ImageSource.camera),
                        icon: const Icon(Icons.photo_camera_outlined),
                        label: const Text('Take photo'),
                      ),
                      const SizedBox(height: 12),
                      OutlinedButton.icon(
                        onPressed: () => _pick(ImageSource.gallery),
                        icon: const Icon(Icons.photo_library_outlined),
                        label: const Text('Choose from gallery'),
                      ),
                    ],
                  ),
                ),
    );
  }
}
