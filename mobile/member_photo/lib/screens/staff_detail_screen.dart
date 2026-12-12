import 'dart:io';

import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';
import '../widgets/member_photo_image.dart';
import 'confirm_upload_screen.dart';

class StaffDetailScreen extends StatefulWidget {
  const StaffDetailScreen({
    super.key,
    required this.session,
    required this.staffId,
    this.initial,
  });

  final SessionController session;
  final int staffId;
  final StaffCard? initial;

  @override
  State<StaffDetailScreen> createState() => _StaffDetailScreenState();
}

class _StaffDetailScreenState extends State<StaffDetailScreen> {
  StaffCard? _staff;
  bool _loading = true;
  String? _error;
  bool _changed = false;
  final _picker = ImagePicker();

  @override
  void initState() {
    super.initState();
    _staff = widget.initial;
    _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = widget.initial == null;
      _error = null;
    });
    try {
      final previous = _staff;
      final s = await widget.session.api.staffDetail(widget.staffId);
      if (!mounted) return;
      if (previous != null && previous.photoCacheKey != s.photoCacheKey) {
        await MemberPhotoImage.evictUrl(previous.photoUrl, previous.photoCacheKey);
      }
      setState(() {
        _staff = s;
        _loading = false;
      });
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.statusCode == 404) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Staff member not available.')),
        );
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
        _error = 'Could not load staff.';
        _loading = false;
      });
    }
  }

  Future<void> _pick(ImageSource source) async {
    final user = widget.session.user;
    if (user != null && !user.canEditStaffPhoto) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('You do not have permission to update staff photos.')),
      );
      return;
    }
    if (!widget.session.photosEnabled) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Photos are not enabled on the server.')),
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
    if (file == null || !mounted || _staff == null) return;

    final staff = _staff!;
    final result = await Navigator.of(context).push<PhotoUploadResult>(
      MaterialPageRoute(
        builder: (_) => ConfirmUploadScreen(
          session: widget.session,
          staffId: staff.id,
          personName: staff.name,
          member: MemberCard(
            id: staff.id,
            name: staff.name,
            regNo: '',
            phone: staff.phone,
            email: staff.email,
            status: staff.status,
            endDate: null,
            packageName: staff.role,
            photoUrl: staff.photoUrl,
            hasPhoto: staff.hasPhoto,
            photoVersion: staff.photoVersion,
          ),
          imageFile: File(file.path),
        ),
      ),
    );
    if (result != null && result.ok && mounted) {
      final old = _staff!;
      await MemberPhotoImage.evictUrl(old.photoUrl, old.photoCacheKey);
      final updated = old.copyWith(
        photoUrl: result.photoUrl.isNotEmpty ? result.photoUrl : old.photoUrl,
        hasPhoto: true,
        photoVersion: result.photoVersion > 0 ? result.photoVersion : old.photoVersion + 1,
      );
      setState(() {
        _staff = updated;
        _changed = true;
      });
    }
  }

  void _pop() {
    Navigator.of(context).pop(_changed ? _staff : null);
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final s = _staff;

    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, result) {
        if (!didPop) _pop();
      },
      child: Scaffold(
        appBar: AppBar(
          title: Text(s?.name ?? 'Staff'),
          leading: IconButton(
            icon: const Icon(Icons.arrow_back),
            onPressed: _pop,
          ),
        ),
        body: _loading
            ? const Center(child: CircularProgressIndicator())
            : _error != null && s == null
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
                            child: (s?.photoUrl.isNotEmpty == true)
                                ? ClipOval(
                                    child: MemberPhotoImage(
                                      photoUrl: s!.photoUrl,
                                      cacheKey: s.photoCacheKey,
                                      width: 144,
                                      height: 144,
                                      placeholder: Icon(
                                        Icons.person,
                                        size: 64,
                                        color: theme.colorScheme.primary,
                                      ),
                                      error: Icon(
                                        Icons.person,
                                        size: 64,
                                        color: theme.colorScheme.primary,
                                      ),
                                    ),
                                  )
                                : Icon(Icons.person, size: 64, color: theme.colorScheme.primary),
                          ),
                        ),
                        const SizedBox(height: 20),
                        Text(
                          s?.name ?? '',
                          textAlign: TextAlign.center,
                          style: theme.textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w700),
                        ),
                        const SizedBox(height: 6),
                        Text(
                          [
                            if (s?.role.isNotEmpty == true) s!.role,
                            if (s?.phone.isNotEmpty == true) s!.phone,
                          ].join(' · '),
                          textAlign: TextAlign.center,
                          style: theme.textTheme.bodyMedium?.copyWith(color: const Color(0xFF64748B)),
                        ),
                        if (s?.status.isNotEmpty == true) ...[
                          const SizedBox(height: 8),
                          Text(
                            s!.status,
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
                                  'This updates the staff profile photo and the small picture on the door check-in screen.',
                                  style: theme.textTheme.bodyMedium?.copyWith(
                                    color: const Color(0xFF475569),
                                    height: 1.4,
                                  ),
                                ),
                                const SizedBox(height: 12),
                                Text(
                                  'Face unlock is separate: the staff member must scan their face once at either door.',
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
      ),
    );
  }
}
