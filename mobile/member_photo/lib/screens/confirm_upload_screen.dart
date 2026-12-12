import 'dart:io';

import 'package:flutter/material.dart';

import '../api_client.dart';
import '../models.dart';
import '../session.dart';

class ConfirmUploadScreen extends StatefulWidget {
  const ConfirmUploadScreen({
    super.key,
    required this.session,
    required this.member,
    required this.imageFile,
    this.staffId,
    this.personName,
  });

  final SessionController session;
  final MemberCard member;
  final File imageFile;
  final int? staffId;
  final String? personName;

  @override
  State<ConfirmUploadScreen> createState() => _ConfirmUploadScreenState();
}

class _ConfirmUploadScreenState extends State<ConfirmUploadScreen> {
  bool _uploading = false;
  String? _error;

  Future<void> _upload() async {
    setState(() {
      _uploading = true;
      _error = null;
    });
    try {
      final result = widget.staffId != null
          ? await widget.session.api.uploadStaffPhoto(
              widget.staffId!,
              widget.imageFile.path,
            )
          : await widget.session.api.uploadPhoto(
              widget.member.id,
              widget.imageFile.path,
            );
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: const Text('Photo saved'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(result.message),
              if (result.faceUnlockNote.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text(
                  result.faceUnlockNote,
                  style: Theme.of(ctx).textTheme.bodySmall?.copyWith(
                        color: const Color(0xFF64748B),
                        height: 1.35,
                      ),
                ),
              ],
            ],
          ),
          actions: [
            FilledButton(
              onPressed: () => Navigator.of(ctx).pop(),
              child: const Text('Done'),
            ),
          ],
        ),
      );
      if (!mounted) return;
      Navigator.of(context).pop(result);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _uploading = false;
        _error = e.message;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _uploading = false;
        _error = 'Upload failed. Check your connection and try again.';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: const Text('Confirm photo')),
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(16),
                  child: Image.file(
                    widget.imageFile,
                    fit: BoxFit.cover,
                  ),
                ),
              ),
              const SizedBox(height: 16),
              Text(
                'Upload for ${widget.personName ?? widget.member.name}?',
                style: theme.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 6),
              Text(
                'This updates their profile photo in the gym app, and sends the same '
                'picture to the door check-in screen (the small face shown when they punch). '
                'It does not turn on face unlock by itself.',
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: const Color(0xFF64748B),
                  height: 1.35,
                ),
              ),
              if (_error != null) ...[
                const SizedBox(height: 12),
                Text(
                  _error!,
                  style: theme.textTheme.bodyMedium?.copyWith(color: theme.colorScheme.error),
                ),
              ],
              const SizedBox(height: 20),
              FilledButton(
                onPressed: _uploading ? null : _upload,
                child: _uploading
                    ? const SizedBox(
                        height: 22,
                        width: 22,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Text('Upload photo'),
              ),
              const SizedBox(height: 10),
              TextButton(
                onPressed: _uploading ? null : () => Navigator.of(context).pop(),
                child: const Text('Retake / cancel'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
