from members.models import MembershipPackage

print("count", MembershipPackage.objects.count())
for p in MembershipPackage.objects.all().order_by("category", "sort_order", "id"):
    print(
        f"id={p.id} name={p.name!r} cat={p.category} prog={p.program_type} "
        f"dur={p.duration_value}{p.duration_unit} sessions={p.session_limit} "
        f"rack={p.rack_rate} base={p.base_rate} active={p.is_active} sort={p.sort_order}"
    )
