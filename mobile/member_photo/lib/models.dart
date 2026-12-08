class BrandInfo {
  final String gymName;
  final String gymShortName;
  final String accentColor;
  final String accentTextColor;
  final String logoUrl;

  const BrandInfo({
    this.gymName = 'Sky High Gym',
    this.gymShortName = 'SHG',
    this.accentColor = '#F97316',
    this.accentTextColor = '#ffffff',
    this.logoUrl = '',
  });

  factory BrandInfo.fromJson(Map<String, dynamic>? json) {
    if (json == null) return const BrandInfo();
    return BrandInfo(
      gymName: (json['gym_name'] as String?)?.trim().isNotEmpty == true
          ? json['gym_name'] as String
          : 'Sky High Gym',
      gymShortName: (json['gym_short_name'] as String?)?.trim().isNotEmpty == true
          ? json['gym_short_name'] as String
          : 'SHG',
      accentColor: (json['accent_color'] as String?)?.trim().isNotEmpty == true
          ? json['accent_color'] as String
          : '#F97316',
      accentTextColor:
          (json['accent_text_color'] as String?)?.trim().isNotEmpty == true
              ? json['accent_text_color'] as String
              : '#ffffff',
      logoUrl: (json['logo_url'] as String?) ?? '',
    );
  }
}

class StaffUser {
  final int id;
  final String email;
  final String username;
  final String name;
  final bool isSuperuser;
  final String jobRole;
  final bool canViewMembers;
  final bool canEditMemberPhoto;

  const StaffUser({
    required this.id,
    required this.email,
    required this.username,
    required this.name,
    required this.isSuperuser,
    required this.jobRole,
    required this.canViewMembers,
    required this.canEditMemberPhoto,
  });

  factory StaffUser.fromJson(Map<String, dynamic> json) {
    return StaffUser(
      id: json['id'] as int? ?? 0,
      email: (json['email'] as String?) ?? '',
      username: (json['username'] as String?) ?? '',
      name: (json['name'] as String?) ?? '',
      isSuperuser: json['is_superuser'] == true,
      jobRole: (json['job_role'] as String?) ?? '',
      canViewMembers: json['can_view_members'] == true,
      canEditMemberPhoto: json['can_edit_member_photo'] == true,
    );
  }
}

class MemberCard {
  final int id;
  final String name;
  final String regNo;
  final String phone;
  final String email;
  final String status;
  final String? endDate;
  final String packageName;
  final String photoUrl;
  final bool hasPhoto;
  final int photoVersion;

  const MemberCard({
    required this.id,
    required this.name,
    required this.regNo,
    required this.phone,
    required this.email,
    required this.status,
    required this.endDate,
    required this.packageName,
    required this.photoUrl,
    required this.hasPhoto,
    this.photoVersion = 0,
  });

  factory MemberCard.fromJson(Map<String, dynamic> json) {
    return MemberCard(
      id: json['id'] as int,
      name: (json['name'] as String?) ?? '',
      regNo: (json['reg_no'] as String?) ?? '',
      phone: (json['phone'] as String?) ?? '',
      email: (json['email'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      endDate: json['end_date'] as String?,
      packageName: (json['package'] as String?) ?? '',
      photoUrl: (json['photo_url'] as String?) ?? '',
      hasPhoto: json['has_photo'] == true,
      photoVersion: (json['photo_version'] as num?)?.toInt() ?? 0,
    );
  }

  MemberCard copyWith({
    String? photoUrl,
    bool? hasPhoto,
    int? photoVersion,
  }) {
    return MemberCard(
      id: id,
      name: name,
      regNo: regNo,
      phone: phone,
      email: email,
      status: status,
      endDate: endDate,
      packageName: packageName,
      photoUrl: photoUrl ?? this.photoUrl,
      hasPhoto: hasPhoto ?? this.hasPhoto,
      photoVersion: photoVersion ?? this.photoVersion,
    );
  }

  /// Stable cache key so overwritten Cloudinary assets refresh in the UI.
  String get photoCacheKey => 'member_${id}_v$photoVersion';
}

class MemberPage {
  final List<MemberCard> results;
  final int page;
  final int pageSize;
  final int total;
  final bool hasMore;
  final String q;

  const MemberPage({
    required this.results,
    required this.page,
    required this.pageSize,
    required this.total,
    required this.hasMore,
    required this.q,
  });
}

class PhotoUploadResult {
  final bool ok;
  final String photoUrl;
  final int photoVersion;
  final int userpicQueued;
  final String message;
  final String faceUnlockNote;
  final String? error;

  const PhotoUploadResult({
    required this.ok,
    this.photoUrl = '',
    this.photoVersion = 0,
    this.userpicQueued = 0,
    this.message = '',
    this.faceUnlockNote = '',
    this.error,
  });
}
