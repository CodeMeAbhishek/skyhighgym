import 'package:cached_network_image/cached_network_image.dart';
import 'package:flutter/material.dart';

import '../config.dart';
import '../models.dart';

/// Gym logo on a white pill, same treatment as the web top bar
/// (logo art has a dark wordmark). Falls back to the bundled SHG mark.
class ShgLogo extends StatelessWidget {
  const ShgLogo({super.key, required this.brand, this.height = 32});

  final BrandInfo brand;
  final double height;

  String get _url {
    final raw = brand.logoUrl.trim();
    if (raw.isEmpty) return '';
    if (raw.startsWith('http')) return raw;
    return '${AppConfig.apiBase}${raw.startsWith('/') ? '' : '/'}$raw';
  }

  @override
  Widget build(BuildContext context) {
    final fallback = Image.asset('assets/app_icon.png', height: height, fit: BoxFit.contain);
    final url = _url;
    return Semantics(
      label: brand.gymName,
      image: true,
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 7, vertical: 3),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(6),
        ),
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: height, maxWidth: height * 4.5),
          child: url.isEmpty
              ? fallback
              : CachedNetworkImage(
                  imageUrl: url,
                  height: height,
                  fit: BoxFit.contain,
                  fadeInDuration: Duration.zero,
                  placeholder: (_, _) => fallback,
                  errorWidget: (_, _, _) => fallback,
                ),
        ),
      ),
    );
  }
}
