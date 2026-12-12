import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';
import 'package:flutter_cache_manager/flutter_cache_manager.dart';

import '../models.dart';

/// Disk + memory cache for member avatars (separate from app-wide default).
final CacheManager memberPhotoCacheManager = CacheManager(
  Config(
    'shgMemberPhotos',
    stalePeriod: const Duration(days: 7),
    maxNrOfCacheObjects: 500,
  ),
);

/// Network avatar with versioned [MemberCard.photoCacheKey] so Cloudinary overwrites refresh.
class MemberPhotoImage extends StatelessWidget {
  const MemberPhotoImage({
    super.key,
    this.member,
    this.photoUrl,
    this.cacheKey,
    required this.width,
    required this.height,
    this.fit = BoxFit.cover,
    this.placeholder,
    this.error,
  });

  final MemberCard? member;
  final String? photoUrl;
  final String? cacheKey;
  final double width;
  final double height;
  final BoxFit fit;
  final Widget? placeholder;
  final Widget? error;

  static Future<void> evict(MemberCard member) async {
    final url = member.photoUrl;
    if (url.isEmpty) return;
    try {
      await CachedNetworkImage.evictFromCache(
        url,
        cacheKey: member.photoCacheKey,
        cacheManager: memberPhotoCacheManager,
      );
    } catch (_) {}
  }

  static Future<void> evictUrl(String url, String cacheKey) async {
    if (url.isEmpty) return;
    try {
      await CachedNetworkImage.evictFromCache(
        url,
        cacheKey: cacheKey,
        cacheManager: memberPhotoCacheManager,
      );
    } catch (_) {}
  }

  static Future<void> evictStaleStaff(List<StaffCard> previous, List<StaffCard> next) async {
    if (previous.isEmpty) return;
    final prevById = {for (final s in previous) s.id: s};
    final tasks = <Future<void>>[];
    for (final nu in next) {
      final old = prevById[nu.id];
      if (old != null && old.photoCacheKey != nu.photoCacheKey) {
        tasks.add(evictUrl(old.photoUrl, old.photoCacheKey));
      }
    }
    if (tasks.isNotEmpty) {
      await Future.wait(tasks);
    }
  }

  static Future<void> evictStale(List<MemberCard> previous, List<MemberCard> next) async {
    if (previous.isEmpty) return;
    final prevById = {for (final m in previous) m.id: m};
    final tasks = <Future<void>>[];
    for (final nu in next) {
      final old = prevById[nu.id];
      if (old != null && old.photoCacheKey != nu.photoCacheKey) {
        tasks.add(evict(old));
      }
    }
    if (tasks.isNotEmpty) {
      await Future.wait(tasks);
    }
  }

  @override
  Widget build(BuildContext context) {
    final url = photoUrl ?? member?.photoUrl ?? '';
    final key = cacheKey ?? member?.photoCacheKey ?? url;
    if (url.isEmpty) {
      return SizedBox(width: width, height: height, child: error ?? const SizedBox.shrink());
    }
    return CachedNetworkImage(
      key: ValueKey<String>(key),
      imageUrl: url,
      cacheKey: key,
      cacheManager: memberPhotoCacheManager,
      width: width,
      height: height,
      fit: fit,
      memCacheWidth: width.isFinite ? (width * 2).round() : null,
      memCacheHeight: height.isFinite ? (height * 2).round() : null,
      placeholder: placeholder != null ? (context, url) => placeholder! : null,
      errorWidget: error != null ? (context, url, err) => error! : null,
    );
  }
}