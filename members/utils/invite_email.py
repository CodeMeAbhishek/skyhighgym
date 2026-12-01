"""
Employee invite email helper.
Sends the invite link to the employee's email via the client/Resend connection.
Domain: noreply@skyhighgym.fitness (configured as RESEND_FROM_EMAIL or CLIENT_EMAIL_HOST_USER).
"""
import logging

from gym_manager.brand import gym_accent_color, gym_branch, gym_name

logger = logging.getLogger(__name__)


def send_employee_invite_email(invite, request=None) -> bool:
    """
    Send the invite activation link to the employee's email.
    Returns True if sent successfully, False on failure.
    Uses client email backend (Resend) so it goes from noreply@skyhighgym.fitness.
    """
    from members.utils.mail import send_client_templated_mail

    employee = invite.employee
    invite_url = invite.get_invite_url(request)

    subject = f'Your invite to {gym_name()} — activate your account'
    context = {
        'subject_title': subject,
        'gym_name': gym_name(),
        'branch': gym_branch(),
        'accent': gym_accent_color(),
        'employee_name': employee.name,
        'job_role_display': employee.get_job_role_display(),
        'invite_url': invite_url,
    }

    try:
        send_client_templated_mail(
            subject=subject,
            template_base='emails/employee_invite',
            context=context,
            recipient_list=[invite.login_email],
            fail_silently=False,
        )
        return True
    except Exception as exc:
        logger.exception(f'Failed to send employee invite email to {invite.login_email}: {exc}')
        return False
