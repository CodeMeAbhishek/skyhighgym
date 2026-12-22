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
  final bool canViewStaff;
  final bool canEditStaffPhoto;
  final bool canOpenVault;
  final bool canViewNotifications;

  const StaffUser({
    required this.id,
    required this.email,
    required this.username,
    required this.name,
    required this.isSuperuser,
    required this.jobRole,
    required this.canViewMembers,
    required this.canEditMemberPhoto,
    this.canViewStaff = false,
    this.canEditStaffPhoto = false,
    this.canOpenVault = false,
    this.canViewNotifications = false,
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
      canViewStaff: json['can_view_staff'] == true,
      canEditStaffPhoto: json['can_edit_staff_photo'] == true,
      canOpenVault: json['can_open_vault'] == true,
      canViewNotifications: json['can_view_notifications'] == true || json['can_open_vault'] == true,
    );
  }
}

class OwnerNotificationItem {
  final int id;
  final String kind;
  final String event;
  final String status;
  final String title;
  final String detail;
  final String message;
  final String surface;
  final String createdAt;
  final bool read;
  final bool otpLive;
  final String otpCode;

  const OwnerNotificationItem({
    required this.id,
    required this.kind,
    required this.event,
    required this.status,
    required this.title,
    required this.detail,
    required this.message,
    required this.surface,
    required this.createdAt,
    required this.read,
    required this.otpLive,
    required this.otpCode,
  });

  factory OwnerNotificationItem.fromJson(Map<String, dynamic> json) {
    return OwnerNotificationItem(
      id: (json['id'] as num?)?.toInt() ?? 0,
      kind: (json['kind'] as String?) ?? '',
      event: (json['event'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      title: (json['title'] as String?) ?? '',
      detail: (json['detail'] as String?) ?? '',
      message: (json['message'] as String?) ?? '',
      surface: (json['surface'] as String?) ?? '',
      createdAt: (json['created_at'] as String?) ?? '',
      read: json['read'] == true,
      otpLive: json['otp_live'] == true,
      otpCode: (json['otp_code'] as String?) ?? '',
    );
  }

  OwnerNotificationItem copyWith({bool? read}) {
    return OwnerNotificationItem(
      id: id,
      kind: kind,
      event: event,
      status: status,
      title: title,
      detail: detail,
      message: message,
      surface: surface,
      createdAt: createdAt,
      read: read ?? this.read,
      otpLive: otpLive,
      otpCode: otpCode,
    );
  }
}

class OwnerNotificationPage {
  final List<OwnerNotificationItem> results;
  final int page;
  final int pageSize;
  final int total;
  final bool hasMore;
  final int unreadCount;

  const OwnerNotificationPage({
    required this.results,
    required this.page,
    required this.pageSize,
    required this.total,
    required this.hasMore,
    required this.unreadCount,
  });
}

class StaffCard {
  final int id;
  final String name;
  final String phone;
  final String email;
  final String role;
  final String status;
  final String photoUrl;
  final bool hasPhoto;
  final int photoVersion;

  const StaffCard({
    required this.id,
    required this.name,
    required this.phone,
    required this.email,
    required this.role,
    required this.status,
    required this.photoUrl,
    required this.hasPhoto,
    this.photoVersion = 0,
  });

  factory StaffCard.fromJson(Map<String, dynamic> json) {
    return StaffCard(
      id: json['id'] as int,
      name: (json['name'] as String?) ?? '',
      phone: (json['phone'] as String?) ?? '',
      email: (json['email'] as String?) ?? '',
      role: (json['role'] as String?) ?? '',
      status: (json['status'] as String?) ?? '',
      photoUrl: (json['photo_url'] as String?) ?? '',
      hasPhoto: json['has_photo'] == true,
      photoVersion: (json['photo_version'] as num?)?.toInt() ?? 0,
    );
  }

  StaffCard copyWith({
    String? photoUrl,
    bool? hasPhoto,
    int? photoVersion,
  }) {
    return StaffCard(
      id: id,
      name: name,
      phone: phone,
      email: email,
      role: role,
      status: status,
      photoUrl: photoUrl ?? this.photoUrl,
      hasPhoto: hasPhoto ?? this.hasPhoto,
      photoVersion: photoVersion ?? this.photoVersion,
    );
  }

  String get photoCacheKey => 'staff_${id}_v$photoVersion';
}

class StaffPage {
  final List<StaffCard> results;
  final int page;
  final int pageSize;
  final int total;
  final bool hasMore;
  final String q;

  const StaffPage({
    required this.results,
    required this.page,
    required this.pageSize,
    required this.total,
    required this.hasMore,
    required this.q,
  });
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

class VaultStatus {
  final bool pinSet;
  final bool unlocked;
  final DateTime? lockedUntil;
  final int hiddenCount;

  const VaultStatus({
    required this.pinSet,
    required this.unlocked,
    this.lockedUntil,
    this.hiddenCount = 0,
  });

  factory VaultStatus.fromJson(Map<String, dynamic> json) {
    final raw = json['locked_until'] as String?;
    return VaultStatus(
      pinSet: json['pin_set'] == true,
      unlocked: json['unlocked'] == true,
      lockedUntil: raw == null ? null : DateTime.tryParse(raw)?.toLocal(),
      hiddenCount: (json['hidden_count'] as num?)?.toInt() ?? 0,
    );
  }
}

class VaultMember {
  final int id;
  final String name;
  final String regNo;
  final String phone;
  final String series;
  final int rs1Invoices;

  const VaultMember({
    required this.id,
    required this.name,
    required this.regNo,
    required this.phone,
    required this.series,
    required this.rs1Invoices,
  });

  factory VaultMember.fromJson(Map<String, dynamic> json) {
    return VaultMember(
      id: json['id'] as int,
      name: (json['name'] as String?) ?? '',
      regNo: (json['reg_no'] as String?) ?? '',
      phone: (json['phone'] as String?) ?? '',
      series: (json['series'] as String?) ?? '',
      rs1Invoices: (json['rs1_invoices'] as num?)?.toInt() ?? 0,
    );
  }
}

class VaultPage {
  final List<VaultMember> results;
  final int page;
  final int total;
  final bool hasMore;

  const VaultPage({
    required this.results,
    required this.page,
    required this.total,
    required this.hasMore,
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
