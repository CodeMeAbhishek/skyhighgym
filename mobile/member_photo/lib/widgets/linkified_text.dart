import 'package:flutter/material.dart';

import '../external_links.dart';

class LinkifiedText extends StatelessWidget {
  const LinkifiedText({
    super.key,
    required this.text,
    this.style,
  });

  final String text;
  final TextStyle? style;

  static const _linkColor = Color(0xFF1D4ED8);

  @override
  Widget build(BuildContext context) {
    final baseStyle = style ?? Theme.of(context).textTheme.bodyLarge;
    final matches = findHttpUrlMatches(text);
    if (matches.isEmpty) {
      return SelectableText(text, style: baseStyle);
    }

    return LayoutBuilder(
      builder: (context, constraints) {
        final maxWidth = constraints.maxWidth.isFinite
            ? constraints.maxWidth
            : MediaQuery.sizeOf(context).width;
        final spans = <InlineSpan>[];
        var cursor = 0;
        for (final match in matches) {
          if (match.start > cursor) {
            spans.add(TextSpan(text: text.substring(cursor, match.start)));
          }
          spans.add(
            WidgetSpan(
              alignment: PlaceholderAlignment.baseline,
              baseline: TextBaseline.alphabetic,
              child: ConstrainedBox(
                constraints: BoxConstraints(maxWidth: maxWidth),
                child: Semantics(
                  link: true,
                  label: 'Open ${match.url}',
                  child: InkWell(
                    key: ValueKey('message-link-${match.url}'),
                    onTap: () => openHttpUrl(context, match.url),
                    child: Text(
                      match.url,
                      style: (baseStyle ?? const TextStyle()).copyWith(
                        color: _linkColor,
                        decoration: TextDecoration.underline,
                        decorationColor: _linkColor,
                      ),
                    ),
                  ),
                ),
              ),
            ),
          );
          if (match.trailing.isNotEmpty) {
            spans.add(TextSpan(text: match.trailing));
          }
          cursor = match.end;
        }
        if (cursor < text.length) {
          spans.add(TextSpan(text: text.substring(cursor)));
        }

        return SelectionArea(
          child: Text.rich(
            TextSpan(style: baseStyle, children: spans),
          ),
        );
      },
    );
  }
}
