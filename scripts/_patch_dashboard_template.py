# -*- coding: utf-8 -*-
from pathlib import Path

path = Path(__file__).resolve().parents[1] / 'members' / 'templates' / 'members' / 'dashboard.html'
text = path.read_text(encoding='utf-8')
marker = '<!-- Analytics Section Header -->'
idx = text.find(marker)
if idx < 0:
    raise SystemExit('marker not found')
head = text[: text.find('{% block content %}')]
tail = text[idx:]

new_content = r'''{% block content %}
{# GymOWl dashboard feature/function parity — SHG Bootstrap styling #}
<div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
    <h1 class="h3 mb-0">Dashboard</h1>
    <div class="d-flex flex-wrap align-items-center gap-2">
        <a href="{% url 'dashboard' %}?from={{ range_from|date:'Y-m-d' }}&amp;to={{ range_to|date:'Y-m-d' }}" class="btn btn-warning btn-sm text-dark fw-semibold">
            <i class="fas fa-sync-alt me-1"></i>Refresh
        </a>
        <form method="get" action="{% url 'members:member_list' %}" class="d-flex gap-1 mb-0">
            <input type="search" name="search" class="form-control form-control-sm" style="min-width:14rem"
                   placeholder="Search &amp; Create New Sales" value="{{ member_search_q }}">
            <button type="submit" class="btn btn-sm btn-outline-primary">Search</button>
        </form>
        <a href="{% url 'members:member_add' %}" class="btn btn-sm btn-primary">New Sale</a>
        {% has_permission request.user 'Member' 'export' as can_export_members %}
        {% if can_export_members %}
        <a href="#" id="downloadExcelBtn" class="btn btn-sm btn-success">Download Member Data</a>
        {% endif %}
    </div>
</div>

<form method="get" action="{% url 'dashboard' %}" class="d-flex flex-wrap align-items-end gap-2 mb-4">
    <div>
        <label class="form-label small mb-0" for="dashFrom">From</label>
        <input type="date" id="dashFrom" name="from" class="form-control form-control-sm" value="{{ range_from|date:'Y-m-d' }}">
    </div>
    <div>
        <label class="form-label small mb-0" for="dashTo">To</label>
        <input type="date" id="dashTo" name="to" class="form-control form-control-sm" value="{{ range_to|date:'Y-m-d' }}">
    </div>
    {% if fu_type %}<input type="hidden" name="fu_type" value="{{ fu_type }}">{% endif %}
    {% if fu_hide %}<input type="hidden" name="fu_hide" value="1">{% endif %}
    <input type="hidden" name="fu_per_page" value="{{ fu_per_page }}">
    <button type="submit" class="btn btn-sm btn-outline-secondary">Apply</button>
</form>

<div class="d-flex align-items-center justify-content-between mb-2">
    <h2 class="h5 mb-0">Follow Ups ( {{ fu_heading_count }} )</h2>
</div>
<div class="card border-0 shadow-sm mb-4" id="dashFollowUps">
    <div class="card-header bg-white d-flex flex-wrap justify-content-between align-items-center gap-2">
        <strong>Follow Ups</strong>
        <div class="d-flex flex-wrap gap-2 align-items-center">
            {% if fu_hide %}
            <a class="btn btn-sm btn-outline-secondary" href="?from={{ range_from|date:'Y-m-d' }}&amp;to={{ range_to|date:'Y-m-d' }}&amp;fu_type={{ fu_type }}&amp;fu_per_page={{ fu_per_page }}">Show</a>
            {% else %}
            <a class="btn btn-sm btn-outline-secondary" href="?from={{ range_from|date:'Y-m-d' }}&amp;to={{ range_to|date:'Y-m-d' }}&amp;fu_hide=1&amp;fu_type={{ fu_type }}&amp;fu_per_page={{ fu_per_page }}">Hide</a>
            {% endif %}
            <form method="get" class="d-flex gap-1 mb-0">
                <input type="hidden" name="from" value="{{ range_from|date:'Y-m-d' }}">
                <input type="hidden" name="to" value="{{ range_to|date:'Y-m-d' }}">
                <select name="fu_type" class="form-select form-select-sm" onchange="this.form.submit()">
                    <option value="all" {% if fu_type == 'all' %}selected{% endif %}>Follow up Type</option>
                    <option value="membership renewal" {% if fu_type == 'membership renewal' %}selected{% endif %}>Membership Renewal</option>
                    <option value="crm follow up" {% if fu_type == 'crm follow up' %}selected{% endif %}>CRM Follow Up</option>
                </select>
                <select name="fu_per_page" class="form-select form-select-sm" onchange="this.form.submit()">
                    <option value="5" {% if fu_per_page == 5 %}selected{% endif %}>5 / page</option>
                    <option value="10" {% if fu_per_page == 10 %}selected{% endif %}>10 / page</option>
                    <option value="25" {% if fu_per_page == 25 %}selected{% endif %}>25 / page</option>
                </select>
            </form>
        </div>
    </div>
    {% if not fu_hide %}
    <div class="table-responsive">
        <table class="table table-hover align-middle mb-0">
            <thead class="table-light">
                <tr>
                    <th>Name &amp; Number</th>
                    <th>Follow Up Type</th>
                    <th>Follow Up Date &amp; Time</th>
                    <th>Convertibility Status</th>
                    <th>Comment</th>
                    <th></th>
                </tr>
            </thead>
            <tbody>
                {% for row in fu_rows %}
                <tr>
                    <td>
                        {% if row.member_id %}
                        <a href="{% url 'members:member_detail' row.member_id %}">{{ row.name }}</a>
                        {% elif row.lead_id %}
                        <a href="{% url 'crm:lead_detail' row.lead_id %}">{{ row.name }}</a>
                        {% else %}
                        {{ row.name }}
                        {% endif %}
                        {% if row.phone %}<div><a href="tel:{{ row.phone }}" class="small">{{ row.phone }}</a></div>{% endif %}
                    </td>
                    <td>{{ row.follow_up_type }}</td>
                    <td class="text-nowrap">{{ row.when|date:"d M, Y g:i A" }}</td>
                    <td>
                        <span class="badge {% if row.score == 'HOT' %}bg-danger{% elif row.score == 'WARM' %}bg-warning text-dark{% else %}bg-secondary{% endif %}">{{ row.status }}</span>
                    </td>
                    <td class="small">{{ row.comment|truncatechars:80 }}</td>
                    <td class="text-end">
                        <div class="dropdown">
                            <button class="btn btn-sm btn-light" type="button" data-bs-toggle="dropdown" aria-expanded="false">
                                <i class="fas fa-ellipsis-v"></i>
                            </button>
                            <ul class="dropdown-menu dropdown-menu-end">
                                {% if row.kind == 'crm' %}
                                <li><a class="dropdown-item" href="{% url 'crm:lead_detail' row.lead_id %}#follow-ups">Followup Response</a></li>
                                <li>
                                    <form method="post" action="{% url 'crm:complete_follow_up' row.pk %}">
                                        {% csrf_token %}
                                        <input type="hidden" name="next" value="{% url 'dashboard' %}?from={{ range_from|date:'Y-m-d' }}&amp;to={{ range_to|date:'Y-m-d' }}">
                                        <button type="submit" class="dropdown-item">Done</button>
                                    </form>
                                </li>
                                {% else %}
                                <li><a class="dropdown-item" href="{% url 'members:member_detail' row.member_id %}">View Profile</a></li>
                                <li><a class="dropdown-item" href="{% url 'members:member_detail' row.member_id %}#notes">Followup Response</a></li>
                                <li><a class="dropdown-item" href="{% url 'members:renew_member' row.member_id %}">Renew / Sale</a></li>
                                {% endif %}
                            </ul>
                        </div>
                    </td>
                </tr>
                {% empty %}
                <tr><td colspan="6" class="text-muted p-3">No follow-ups.</td></tr>
                {% endfor %}
            </tbody>
        </table>
    </div>
    {% if fu_page_obj.has_other_pages %}
    <div class="card-footer bg-white d-flex justify-content-between align-items-center">
        <div>
            {% if fu_page_obj.has_previous %}
            <a class="btn btn-sm btn-outline-secondary" href="?from={{ range_from|date:'Y-m-d' }}&amp;to={{ range_to|date:'Y-m-d' }}&amp;fu_type={{ fu_type }}&amp;fu_per_page={{ fu_per_page }}&amp;fu_page={{ fu_page_obj.previous_page_number }}">&laquo; Previous</a>
            {% endif %}
        </div>
        <span class="small text-muted">Page {{ fu_page_obj.number }} / {{ fu_page_obj.paginator.num_pages }}</span>
        <div>
            {% if fu_page_obj.has_next %}
            <a class="btn btn-sm btn-outline-secondary" href="?from={{ range_from|date:'Y-m-d' }}&amp;to={{ range_to|date:'Y-m-d' }}&amp;fu_type={{ fu_type }}&amp;fu_per_page={{ fu_per_page }}&amp;fu_page={{ fu_page_obj.next_page_number }}">Next &raquo;</a>
            {% endif %}
        </div>
    </div>
    {% endif %}
    {% else %}
    <div class="card-body text-muted">Follow ups hidden.</div>
    {% endif %}
</div>

<h2 class="h5 mb-3">Overview</h2>
<div class="row g-2 mb-4">
    <div class="col-6 col-md-4 col-xl">
        <a href="{% url 'members:active_members' %}" class="text-decoration-none">
            <div class="card h-100 border-0 shadow-sm text-white" style="background:#5b8def">
                <div class="card-body py-3">
                    <div class="fw-semibold mb-2">Members</div>
                    <div class="d-flex justify-content-between"><span>Active</span><strong>{{ overview_active_count }}</strong></div>
                    <div class="d-flex justify-content-between"><span>Upcoming</span><strong>{{ overview_upcoming_count }}</strong></div>
                </div>
            </div>
        </a>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <a href="{% url 'crm:follow_up_queue' %}" class="text-decoration-none">
            <div class="card h-100 border-0 shadow-sm text-white" style="background:#c47a3a">
                <div class="card-body py-3">
                    <div class="fw-semibold mb-2">Follow Ups Overview</div>
                    <div class="d-flex justify-content-between"><span>Total</span><strong>{{ overview_fu_total }}</strong></div>
                    <div class="d-flex justify-content-between"><span>Done</span><strong>{{ overview_fu_done }}</strong></div>
                </div>
            </div>
        </a>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <a href="{% url 'crm:lead_list' %}?pipeline=open" class="text-decoration-none">
            <div class="card h-100 border-0 shadow-sm text-white" style="background:#3aa6a0">
                <div class="card-body py-3">
                    <div class="fw-semibold mb-2">Enquiry Overview</div>
                    <div class="d-flex justify-content-between"><span>New Enquiries</span><strong>{{ overview_new_leads_count }}</strong></div>
                    <div class="d-flex justify-content-between"><span>Sales</span><strong>{{ overview_enquiry_sales_count }}</strong></div>
                </div>
            </div>
        </a>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <a href="{% url 'members:attendance' %}" class="text-decoration-none">
            <div class="card h-100 border-0 shadow-sm text-white" style="background:#c4a35a">
                <div class="card-body py-3">
                    <div class="fw-semibold mb-2">Attendance</div>
                    <div class="d-flex justify-content-between"><span>Attendance</span><strong>{{ overview_present_count }}</strong></div>
                    <div class="d-flex justify-content-between"><span>Absent</span><strong>{{ overview_absent_count }}</strong></div>
                </div>
            </div>
        </a>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <a href="{% url 'members:member_list' %}?birthday_today=true" class="text-decoration-none">
            <div class="card h-100 border-0 shadow-sm text-white" style="background:#d4b06a">
                <div class="card-body py-3">
                    <div class="fw-semibold mb-2">Today's Events</div>
                    <div class="d-flex justify-content-between"><span>Birthday</span><strong>{{ overview_birthday_count }}</strong></div>
                    <div class="d-flex justify-content-between"><span>Anniversary</span><strong>{{ overview_anniversary_count }}</strong></div>
                </div>
            </div>
        </a>
    </div>
</div>
<div class="row g-2 mb-4">
    <div class="col-6 col-md-4 col-xl">
        <a href="{% url 'members:report_sales' %}" class="text-decoration-none">
            <div class="card h-100 border-0 shadow-sm text-white" style="background:#3d8b5a">
                <div class="card-body py-3">
                    <div class="fw-semibold mb-2">Total Sales</div>
                    <div class="d-flex justify-content-between"><span>Number</span><strong>{{ sales_total_n }}</strong></div>
                    <div class="d-flex justify-content-between"><span>Amount</span><strong>₹{{ sales_total_amt }}</strong></div>
                </div>
            </div>
        </a>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <div class="card h-100 border-0 shadow-sm text-white" style="background:#7a5ea8">
            <div class="card-body py-3">
                <div class="row g-0">
                    <div class="col-6 pe-2">
                        <div class="small mb-1">Fresh Sales</div>
                        <div>Number <strong>{{ sales_fresh_n }}</strong></div>
                        <div>Amount <strong>₹{{ sales_fresh_amt }}</strong></div>
                    </div>
                    <div class="col-6 ps-2">
                        <div class="small mb-1">Renewal Sales</div>
                        <div>Number <strong>{{ sales_renewal_n }}</strong></div>
                        <div>Amount <strong>₹{{ sales_renewal_amt }}</strong></div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <a href="{% url 'members:incomplete_info_members' %}" class="text-decoration-none">
            <div class="card h-100 border-0 shadow-sm text-white" style="background:#7fbf4d">
                <div class="card-body py-3">
                    <div class="fw-semibold mb-2">Balance Payment</div>
                    <div class="d-flex justify-content-between"><span>Paid</span><strong>₹{{ sales_balance_paid_amt }}</strong></div>
                    <div class="d-flex justify-content-between"><span>Due</span><strong>₹{{ sales_balance_due_amt }}</strong></div>
                </div>
            </div>
        </a>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <div class="card h-100 border-0 shadow-sm text-white" style="background:#6b4f9a">
            <div class="card-body py-3">
                <div class="row g-0">
                    <div class="col-6 pe-2">
                        <div class="small mb-1">Transformation Fresh</div>
                        <div>Number <strong>{{ sales_xf_fresh_n }}</strong></div>
                        <div>Amount <strong>₹{{ sales_xf_fresh_amt }}</strong></div>
                    </div>
                    <div class="col-6 ps-2">
                        <div class="small mb-1">Transformation Renewal</div>
                        <div>Number <strong>{{ sales_xf_renewal_n }}</strong></div>
                        <div>Amount <strong>₹{{ sales_xf_renewal_amt }}</strong></div>
                    </div>
                </div>
            </div>
        </div>
    </div>
</div>
<div class="row g-2 mb-4">
    <div class="col-6 col-md-4 col-xl">
        <div class="card h-100 border-0 shadow-sm text-white" style="background:#3aa6a0">
            <div class="card-body py-3">
                <div class="fw-semibold mb-2">Total PT Sales</div>
                <div class="d-flex justify-content-between"><span>Number</span><strong>{{ sales_pp_n }}</strong></div>
                <div class="d-flex justify-content-between"><span>Amount</span><strong>₹{{ sales_pp_amt }}</strong></div>
            </div>
        </div>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <div class="card h-100 border-0 shadow-sm text-white" style="background:#c47a3a">
            <div class="card-body py-3">
                <div class="fw-semibold mb-2">Sales</div>
                <div class="d-flex justify-content-between"><span>Upgrade</span><strong>{{ sales_upgrades_n }} / {{ sales_upgrades_n }}</strong></div>
                <div class="d-flex justify-content-between"><span>Transfer</span><strong>{{ sales_transfers_n }} / {{ sales_transfers_n }}</strong></div>
            </div>
        </div>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <div class="card h-100 border-0 shadow-sm text-white" style="background:#5b8def">
            <div class="card-body py-3">
                <div class="row g-0">
                    <div class="col-6 pe-2">
                        <div class="small mb-1">Fresh PT Sales</div>
                        <div>Number <strong>{{ sales_pp_fresh_n }}</strong></div>
                        <div>Amount <strong>₹{{ sales_pp_fresh_amt }}</strong></div>
                    </div>
                    <div class="col-6 ps-2">
                        <div class="small mb-1">PT Renewal Sales</div>
                        <div>Number <strong>{{ sales_pp_renewal_n }}</strong></div>
                        <div>Amount <strong>₹{{ sales_pp_renewal_amt }}</strong></div>
                    </div>
                </div>
            </div>
        </div>
    </div>
    <div class="col-6 col-md-4 col-xl">
        <div class="card h-100 border-0 shadow-sm text-white" style="background:#6fbf73">
            <div class="card-body py-3">
                <div class="fw-semibold mb-2">Live Members <span class="badge bg-danger">LIVE</span></div>
                <div class="display-6 fw-bold">{{ live_members_count }} <span class="fs-6">Live</span></div>
            </div>
        </div>
    </div>
</div>

<h2 class="h5 mb-3">Members Overview</h2>
<div class="row g-3 mb-4">
    <div class="col-md-5">
        <div class="card border-0 shadow-sm h-100">
            <div class="card-header bg-white"><strong>Lead Types</strong></div>
            <div class="card-body">
                <div class="text-center mb-2"><span class="display-6">{{ lead_types_total }}</span></div>
                <ul class="list-group list-group-flush">
                    {% for row in lead_types_chart %}
                    <li class="list-group-item d-flex justify-content-between px-0">
                        <span>{{ row.source__name|default:"Unknown" }}</span>
                        <strong>{{ row.count }}</strong>
                    </li>
                    {% empty %}
                    <li class="list-group-item text-muted px-0">No lead data in range.</li>
                    {% endfor %}
                </ul>
            </div>
        </div>
    </div>
    <div class="col-md-7">
        <div class="card border-0 shadow-sm h-100">
            <div class="card-header bg-white"><strong>Members Counting by Trend</strong></div>
            <div class="card-body">
                <div class="mb-2"><span class="text-info fw-semibold">Active Members:</span> {{ overview_active_count }}</div>
                <div class="mb-2"><span class="text-danger fw-semibold">Inactive Members:</span> {{ overview_inactive_count }}</div>
                <div class="mb-3"><span class="text-warning fw-semibold">Upcoming Members:</span> {{ overview_upcoming_count }}</div>
                <canvas id="membersTrendChart" height="120"></canvas>
            </div>
        </div>
    </div>
</div>

{% if today_punches is not None %}
<div class="row mb-4">
    <div class="col-12">
        <div class="card border-0 shadow-sm">
            <div class="card-header bg-dark text-white d-flex flex-wrap justify-content-between align-items-center gap-2">
                <h6 class="m-0 font-weight-bold"><i class="fas fa-fingerprint me-2"></i>Today’s biometric check-ins</h6>
                <div class="d-flex flex-wrap gap-2 align-items-center">
                    <span class="badge bg-success">{{ today_checkin_count }} members</span>
                    {% if unmapped_punch_count %}
                    <a href="{% url 'members:unmapped_punches' %}" class="badge bg-warning text-dark text-decoration-none">{{ unmapped_punch_count }} unmapped</a>
                    {% endif %}
                    <a href="{% url 'members:attendance' %}" class="btn btn-sm btn-outline-light">Attendance</a>
                </div>
            </div>
            <div class="card-body p-0">
                {% if today_punches %}
                <div class="table-responsive" style="max-height: 220px; overflow-y: auto;">
                    <table class="table table-sm table-hover mb-0 align-middle">
                        <thead class="table-light sticky-top"><tr><th>Time</th><th>Member</th><th>Verify</th><th>PIN</th></tr></thead>
                        <tbody>
                            {% for punch in today_punches %}
                            <tr {% if not punch.member_id %}class="table-warning"{% endif %}>
                                <td class="text-nowrap">{{ punch.punched_at|date:"H:i" }}</td>
                                <td>{% if punch.member %}<a href="{% url 'members:member_detail' punch.member.pk %}">{{ punch.member.name }}</a>{% else %}<span class="text-muted">Unmapped</span>{% endif %}</td>
                                <td><span class="badge bg-secondary">{{ punch.verify_label }}</span></td>
                                <td><code>{{ punch.pin }}</code></td>
                            </tr>
                            {% endfor %}
                        </tbody>
                    </table>
                </div>
                {% else %}
                <p class="text-muted mb-0 p-3">No punches received today yet.</p>
                {% endif %}
            </div>
        </div>
    </div>
</div>
{% endif %}

'''

path.write_text(head + new_content + tail, encoding='utf-8')
print('OK', path.stat().st_size)
