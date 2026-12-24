import 'package:flutter_test/flutter_test.dart';
import 'package:member_photo/external_links.dart';
import 'package:member_photo/theme.dart';
import 'package:member_photo/models.dart';

void main() {
  test('parseHexColor reads SHG accent', () {
    expect(parseHexColor('#E53935').toARGB32(), 0xFFE53935);
    expect(parseHexColor('F97316').toARGB32(), 0xFFF97316);
  });

  test('BrandInfo defaults', () {
    const brand = BrandInfo();
    expect(brand.gymName, 'Sky High Gym');
    expect(brand.accentColor, '#F97316');
  });

  test('extractHttpUrls keeps invoice share links', () {
    const body =
        'Dear Member, payment received.\nInvoice: https://invoice.skyhighgym.fitness/i/abc123/.';
    expect(
      extractHttpUrls(body),
      ['https://invoice.skyhighgym.fitness/i/abc123/'],
    );
    expect(
      firstInvoiceShareUrl(body),
      'https://invoice.skyhighgym.fitness/i/abc123/',
    );
  });

  test('StaffUser reads notification flag', () {
    final owner = StaffUser.fromJson({
      'id': 1,
      'can_view_notifications': true,
    });
    final staff = StaffUser.fromJson({
      'id': 2,
      'can_view_members': true,
    });
    expect(owner.canViewNotifications, isTrue);
    expect(staff.canViewNotifications, isFalse);
  });
}
