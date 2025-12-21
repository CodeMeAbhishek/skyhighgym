"""
Audit logging utilities and decorators for comprehensive system tracking.
"""
from functools import wraps
from django.utils import timezone
from django.contrib.auth.models import User
from django.http import HttpRequest
from django.db import models
import json
import logging

from .models import AuditLog, ActivityLog

logger = logging.getLogger(__name__)


def get_client_ip(request):
    """Get client IP address from request."""
    x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
    if x_forwarded_for:
        ip = x_forwarded_for.split(',')[0]
    else:
        ip = request.META.get('REMOTE_ADDR')
    return ip


def get_user_agent(request):
    """Get user agent string from request."""
    return request.META.get('HTTP_USER_AGENT', '')


def log_audit(model_name, object_id, action, before_data=None, after_data=None, 
              user=None, request=None, reason="", session_key=""):
    """
    Log an audit entry for model changes.
    
    Args:
        model_name: Name of the model (e.g., 'Member', 'PaymentHistory')
        object_id: ID of the object that was changed
        action: Type of action (CREATE, UPDATE, DELETE, VIEW, etc.)
        before_data: Data before the change (for updates/deletes)
        after_data: Data after the change (for creates/updates)
        user: User who made the change
        request: HTTP request object (for IP, user agent)
        reason: Optional reason for the change
        session_key: Session key for tracking
    """
    try:
        ip_address = None
        user_agent = ""
        
        if request:
            ip_address = get_client_ip(request)
            user_agent = get_user_agent(request)
            if not user and hasattr(request, 'user'):
                user = request.user if request.user.is_authenticated else None
            if not session_key:
                session_key = request.session.session_key or ""
        
        AuditLog.objects.create(
            model_name=model_name,
            object_id=str(object_id),
            action=action,
            before_data=before_data,
            after_data=after_data,
            changed_by=user,
            ip_address=ip_address,
            user_agent=user_agent,
            reason=reason,
            session_key=session_key
        )
    except Exception as e:
        logger.error(f"Failed to log audit entry: {e}")


def log_activity(user, action, description, request=None, additional_data=None):
    """
    Log user activity.
    
    Args:
        user: User who performed the activity
        action: Short description of the action
        description: Detailed description
        request: HTTP request object (for IP, user agent)
        additional_data: Additional context data
    """
    try:
        ip_address = None
        user_agent = ""
        session_key = ""
        
        if request:
            ip_address = get_client_ip(request)
            user_agent = get_user_agent(request)
            session_key = request.session.session_key or ""
        
        ActivityLog.objects.create(
            user=user,
            action=action,
            description=description,
            ip_address=ip_address,
            user_agent=user_agent,
            session_key=session_key,
            additional_data=additional_data
        )
    except Exception as e:
        logger.error(f"Failed to log activity: {e}")


def audit_action(action, model_name=None, reason=""):
    """
    Decorator to automatically log audit entries for view functions.
    
    Args:
        action: Type of action (CREATE, UPDATE, DELETE, VIEW, etc.)
        model_name: Override model name (defaults to function name)
        reason: Optional reason for the action
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            # Execute the view function
            response = view_func(request, *args, **kwargs)
            
            # Log the audit entry
            try:
                model = model_name or view_func.__name__
                object_id = kwargs.get('pk', 'unknown')
                
                log_audit(
                    model_name=model,
                    object_id=object_id,
                    action=action,
                    user=request.user if request.user.is_authenticated else None,
                    request=request,
                    reason=reason
                )
            except Exception as e:
                logger.error(f"Failed to log audit for {view_func.__name__}: {e}")
            
            return response
        return wrapper
    return decorator


class AuditableMixin:
    """
    Mixin to add audit capabilities to any model.
    """
    
    def save_with_audit(self, user=None, request=None, reason="", action="UPDATE"):
        """
        Save the model instance with audit logging.
        
        Args:
            user: User making the change
            request: HTTP request object
            reason: Reason for the change
            action: Type of action (CREATE, UPDATE)
        """
        # Get data before save for updates
        before_data = None
        if self.pk:
            try:
                old_instance = self.__class__.objects.get(pk=self.pk)
                before_data = self._get_model_data(old_instance)
            except self.__class__.DoesNotExist:
                pass
        
        # Save the instance
        super().save()
        
        # Get data after save
        after_data = self._get_model_data(self)
        
        # Log the audit entry
        log_audit(
            model_name=self.__class__.__name__,
            object_id=self.pk,
            action=action,
            before_data=before_data,
            after_data=after_data,
            user=user,
            request=request,
            reason=reason
        )
    
    def delete_with_audit(self, user=None, request=None, reason=""):
        """
        Delete the model instance with audit logging.
        
        Args:
            user: User making the change
            request: HTTP request object
            reason: Reason for the deletion
        """
        # Get data before deletion
        before_data = self._get_model_data(self)
        
        # Log the audit entry
        log_audit(
            model_name=self.__class__.__name__,
            object_id=self.pk,
            action="DELETE",
            before_data=before_data,
            after_data=None,
            user=user,
            request=request,
            reason=reason
        )
        
        # Delete the instance
        super().delete()
    
    def _get_model_data(self, instance):
        """
        Get serializable data from a model instance.
        
        Args:
            instance: Model instance to serialize
            
        Returns:
            dict: Serialized model data
        """
        data = {}
        for field in instance._meta.fields:
            value = getattr(instance, field.name)
            if isinstance(value, models.Model):
                data[field.name] = f"{value.__class__.__name__}#{value.pk}"
            elif hasattr(value, 'isoformat'):  # datetime/date objects
                data[field.name] = value.isoformat()
            else:
                data[field.name] = str(value) if value is not None else None
        return data


def track_user_activity(action, description=""):
    """
    Decorator to track user activity in views.
    
    Args:
        action: Short description of the action
        description: Detailed description (defaults to action)
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            # Execute the view function
            response = view_func(request, *args, **kwargs)
            
            # Log the activity
            if request.user.is_authenticated:
                try:
                    log_activity(
                        user=request.user,
                        action=action,
                        description=description or action,
                        request=request
                    )
                except Exception as e:
                    logger.error(f"Failed to log activity for {view_func.__name__}: {e}")
            
            return response
        return wrapper
    return decorator
