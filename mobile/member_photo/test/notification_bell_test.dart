import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:member_photo/api_client.dart';
import 'package:member_photo/external_links.dart';
import 'package:member_photo/models.dart';
import 'package:member_photo/screens/notifications_screen.dart';
import 'package:member_photo/screens/search_screen.dart';
import 'package:member_photo/session.dart';

http.Response _json(Map<String, dynamic> body, {int status = 200}) {
  return http.Response(jsonEncode(body), status, headers: {
    'content-type': 'application/json',
  });
}

ApiClient _client({required List<Map<String, dynamic>> notifications}) {
  return ApiClient(
    httpClient: MockClient((request) async {
      final path = request.url.path;
      if (path.endsWith('/members/search/')) {
        return _json({
          'ok': true,
          'results': [],
          'page': 1,
          'page_size': 25,
          'total': 0,
          'has_more': false,
          'q': '',
        });
      }
      if (path.endsWith('/notifications/unread-count/')) {
        return _json({'ok': true, 'unread_count': 3});
      }
      if (path.endsWith('/notifications/')) {
        return _json({
          'ok': true,
          'results': notifications,
          'page': 1,
          'page_size': 25,
          'total': notifications.length,
          'has_more': false,
          'unread_count': 3,
        });
      }
      if (path.contains('/notifications/') && path.endsWith('/read/')) {
        return _json({'ok': true, 'unread_count': 2});
      }
      if (path.contains('/notifications/') && path.endsWith('/unread/')) {
        return _json({'ok': true, 'unread_count': 3});
      }
      if (path.endsWith('/notifications/read-all/')) {
        return _json({'ok': true, 'unread_count': 0});
      }
      return _json({'ok': false, 'error': 'missing $path'}, status: 404);
    }),
  );
}

SessionController _session({
  required bool owner,
  required ApiClient api,
}) {
  final session = SessionController(api: api);
  session.user = StaffUser(
    id: owner ? 1 : 2,
    email: owner ? 'owner@example.com' : 'staff@example.com',
    username: owner ? 'owner' : 'staff',
    name: owner ? 'Owner' : 'Staff',
    isSuperuser: owner,
    jobRole: owner ? 'gym_owner' : 'front_desk',
    canViewMembers: true,
    canEditMemberPhoto: true,
    canOpenVault: owner,
    canViewNotifications: owner,
  );
  return session;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('owner sees notification bell and unread badge', (tester) async {
    final session = _session(
      owner: true,
      api: _client(notifications: const []),
    );
    await tester.pumpWidget(MaterialApp(home: SearchScreen(session: session)));
    await tester.pumpAndSettle();

    expect(find.byTooltip('Notifications, 3 unread'), findsOneWidget);
    expect(find.text('3'), findsOneWidget);

    await tester.tap(find.byTooltip('Notifications, 3 unread'));
    await tester.pumpAndSettle();
    expect(find.text('Notifications'), findsOneWidget);
    expect(find.text('No notifications yet'), findsOneWidget);
    expect(find.text('Login'), findsOneWidget);
    expect(find.text('OTP'), findsOneWidget);
    expect(find.text('SMS'), findsOneWidget);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('staff does not see the notification bell', (tester) async {
    final session = _session(
      owner: false,
      api: _client(notifications: const []),
    );
    await tester.pumpWidget(MaterialApp(home: SearchScreen(session: session)));
    await tester.pumpAndSettle();

    expect(find.byTooltip('Notifications'), findsNothing);
    expect(find.byTooltip('Notifications, 3 unread'), findsNothing);
    expect(find.byIcon(Icons.notifications_outlined), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('notifications screen shows live OTP and SMS filters', (tester) async {
    final session = _session(
      owner: true,
      api: _client(
        notifications: [
          {
            'id': 11,
            'kind': 'otp',
            'event': 'otp_issued',
            'status': 'info',
            'title': 'Excel download OTP',
            'detail': 'owner requested a code. Expires in 5 minutes.',
            'surface': 'web',
            'created_at': DateTime.now().toIso8601String(),
            'read': false,
            'otp_live': true,
            'otp_code': '654321',
          },
          {
            'id': 12,
            'kind': 'sms',
            'event': 'sms_skipped',
            'status': 'skipped',
            'title': 'SMS skipped: Notify Member',
            'detail': 'New membership payment · sms_gate_off · ******1111',
            'surface': '',
            'created_at': DateTime.now().toIso8601String(),
            'read': true,
            'otp_live': false,
            'otp_code': '',
          },
        ],
      ),
    );

    await tester.pumpWidget(
      MaterialApp(home: NotificationsScreen(session: session)),
    );
    await tester.pumpAndSettle();

    expect(find.text('Excel download OTP'), findsOneWidget);
    expect(find.text('SMS skipped: Notify Member'), findsOneWidget);

    await tester.tap(find.text('SMS'));
    await tester.pumpAndSettle();
    expect(find.text('Sent'), findsOneWidget);
    expect(find.text('Skipped'), findsOneWidget);
    expect(find.text('Failed'), findsOneWidget);

    await tester.tap(find.text('Excel download OTP'));
    await tester.pumpAndSettle();
    expect(find.text('Notification'), findsOneWidget);
    expect(find.text('Verification code'), findsOneWidget);
    expect(find.text('654321'), findsOneWidget);
    expect(find.text('Copy'), findsOneWidget);
  });

  testWidgets('long press offers mark as read', (tester) async {
    final session = _session(
      owner: true,
      api: _client(
        notifications: [
          {
            'id': 21,
            'kind': 'sms',
            'event': 'sms_sent',
            'status': 'sent',
            'title': 'SMS delivered: Test Member',
            'detail': 'Dear Test Member, Happy Birthday from Sky High Gym and Fitness! Wishing you a strong year ahead.',
            'message': 'Dear Test Member, Happy Birthday from Sky High Gym and Fitness! Wishing you a strong year ahead.',
            'surface': '',
            'created_at': DateTime.now().toIso8601String(),
            'read': false,
            'otp_live': false,
            'otp_code': '',
          },
        ],
      ),
    );
    await tester.pumpWidget(
      MaterialApp(home: NotificationsScreen(session: session)),
    );
    await tester.pumpAndSettle();
    await tester.longPress(find.text('SMS delivered: Test Member'));
    await tester.pumpAndSettle();
    expect(find.text('Mark as read'), findsOneWidget);
    expect(find.text('Open'), findsOneWidget);
  });

  testWidgets('notification detail makes invoice link tappable', (tester) async {
    const invoiceUrl =
        'https://invoice.skyhighgym.fitness/i/testInvoiceShareTokenValue123/';
    Uri? opened;
    ExternalLinks.open = (uri) async {
      opened = uri;
      return true;
    };
    addTearDown(() {
      ExternalLinks.open = ExternalLinks.openWithLauncher;
    });

    final session = _session(
      owner: true,
      api: _client(
        notifications: [
          {
            'id': 31,
            'kind': 'sms',
            'event': 'sms_sent',
            'status': 'sent',
            'title': 'SMS delivered: Pay Member',
            'detail':
                'Dear Pay Member, this is to confirm that we have received a payment of Rs. 1500 Plan Name: Gym, Duration: 1 Month, Start Date: 22-12-2026, End Date: 21-01-2027 Regards Skyhigh Gym and Fitness.\nInvoice: $invoiceUrl',
            'message':
                'Dear Pay Member, this is to confirm that we have received a payment of Rs. 1500 Plan Name: Gym, Duration: 1 Month, Start Date: 22-12-2026, End Date: 21-01-2027 Regards Skyhigh Gym and Fitness.\nInvoice: $invoiceUrl',
            'surface': '',
            'created_at': DateTime.now().toIso8601String(),
            'read': true,
            'otp_live': false,
            'otp_code': '',
          },
        ],
      ),
    );

    await tester.pumpWidget(
      MaterialApp(home: NotificationsScreen(session: session)),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('SMS delivered: Pay Member'));
    await tester.pumpAndSettle();

    expect(find.text('Open invoice'), findsOneWidget);
    expect(
      find.textContaining(invoiceUrl, findRichText: true),
      findsWidgets,
    );

    await tester.tap(find.text('Open invoice'));
    await tester.pumpAndSettle();
    expect(opened, Uri.parse(invoiceUrl));

    opened = null;
    await tester.tap(find.byKey(ValueKey('message-link-$invoiceUrl')));
    await tester.pumpAndSettle();
    expect(opened, Uri.parse(invoiceUrl));
  });

  testWidgets('notification preview keeps sent time at the bottom right', (tester) async {
    const sentAt = '2026-12-24T19:25:54+05:30';
    final session = _session(
      owner: true,
      api: _client(
        notifications: [
          {
            'id': 41,
            'kind': 'sms',
            'event': 'sms_sent',
            'status': 'sent',
            'title': 'SMS delivered: Follow-up Member',
            'detail':
                'Dear Follow-up Member, we missed you at Sky High Gym. Please visit soon so we can help you stay on track with your training. This preview is long enough that a joined subtitle would hide the send time.',
            'message':
                'Dear Follow-up Member, we missed you at Sky High Gym. Please visit soon so we can help you stay on track with your training. This preview is long enough that a joined subtitle would hide the send time.',
            'surface': '',
            'created_at': sentAt,
            'read': true,
            'otp_live': false,
            'otp_code': '',
          },
        ],
      ),
    );

    await tester.pumpWidget(
      MaterialApp(home: NotificationsScreen(session: session)),
    );
    await tester.pumpAndSettle();

    final local = DateTime.parse(sentAt).toLocal();
    final hh = local.hour.toString().padLeft(2, '0');
    final min = local.minute.toString().padLeft(2, '0');
    final dd = local.day.toString().padLeft(2, '0');
    final mm = local.month.toString().padLeft(2, '0');
    final listTime = '$hh:$min';
    final detailStampText = '$dd-$mm-${local.year} $hh:$min';

    final timeFinder = find.byKey(const ValueKey('notification-time-41'));
    expect(timeFinder, findsOneWidget);
    expect(tester.widget<Text>(timeFinder).data, listTime);

    final row = tester.getRect(find.byKey(const ValueKey(41)));
    final time = tester.getRect(timeFinder);
    expect(time.right, closeTo(row.right, 20));
    expect(time.bottom, closeTo(row.bottom, 16));
    expect(time.left, greaterThan(row.center.dx));

    await tester.tap(find.text('SMS delivered: Follow-up Member'));
    await tester.pumpAndSettle();
    final detailTime = find.byKey(const ValueKey('notification-detail-time'));
    expect(detailTime, findsOneWidget);
    expect(find.text(detailStampText), findsOneWidget);
    final detailCard = tester.getRect(find.byKey(const ValueKey('notification-detail-preview')));
    final detailStamp = tester.getRect(detailTime);
    expect(detailStamp.right, closeTo(detailCard.right, 20));
    expect(detailStamp.bottom, closeTo(detailCard.bottom, 16));
  });
}
