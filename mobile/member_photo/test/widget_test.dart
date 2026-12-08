import 'package:flutter_test/flutter_test.dart';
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
}
