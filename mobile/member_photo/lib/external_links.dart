import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

const invoiceShareHost = 'invoice.skyhighgym.fitness';

final _httpUrlPattern = RegExp(r'https?://[^\s]+', caseSensitive: false);
const _trailingUrlPunctuation = '.,;:)]}>\'"';

class HttpUrlMatch {
  const HttpUrlMatch({
    required this.start,
    required this.end,
    required this.url,
    required this.trailing,
  });

  final int start;
  final int end;
  final String url;
  final String trailing;
}

String trimHttpUrl(String raw) {
  var url = raw;
  while (url.isNotEmpty && _trailingUrlPunctuation.contains(url[url.length - 1])) {
    url = url.substring(0, url.length - 1);
  }
  return url;
}

List<HttpUrlMatch> findHttpUrlMatches(String text) {
  final matches = <HttpUrlMatch>[];
  for (final match in _httpUrlPattern.allMatches(text)) {
    final raw = match.group(0) ?? '';
    final url = trimHttpUrl(raw);
    if (url.isEmpty) continue;
    matches.add(
      HttpUrlMatch(
        start: match.start,
        end: match.end,
        url: url,
        trailing: raw.substring(url.length),
      ),
    );
  }
  return matches;
}

List<String> extractHttpUrls(String text) {
  return [for (final match in findHttpUrlMatches(text)) match.url];
}

bool isInvoiceShareUrl(String url) {
  final uri = Uri.tryParse(url);
  if (uri == null) return false;
  if (uri.scheme != 'https' && uri.scheme != 'http') return false;
  return uri.host.toLowerCase() == invoiceShareHost && uri.path.startsWith('/i/');
}

String? firstInvoiceShareUrl(String text) {
  for (final url in extractHttpUrls(text)) {
    if (isInvoiceShareUrl(url)) return url;
  }
  return null;
}

class ExternalLinks {
  ExternalLinks._();

  static Future<bool> Function(Uri uri) open = openWithLauncher;

  static Future<bool> openWithLauncher(Uri uri) async {
    if (uri.scheme != 'http' && uri.scheme != 'https') return false;
    return launchUrl(uri, mode: LaunchMode.externalApplication);
  }
}

Future<void> openHttpUrl(BuildContext context, String url) async {
  final uri = Uri.tryParse(url);
  if (uri == null || (uri.scheme != 'http' && uri.scheme != 'https')) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not open that link.')),
      );
    }
    return;
  }
  var ok = false;
  try {
    ok = await ExternalLinks.open(uri);
  } catch (_) {
    ok = false;
  }
  if (!ok && context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Could not open that link.')),
    );
  }
}
