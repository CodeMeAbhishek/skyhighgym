/**
 * Professional Notification System
 * Auto-dismisses notifications after 4-5 seconds with smooth animations
 */

// Define notification functions in global scope immediately (defined again at end for convenience)

document.addEventListener('DOMContentLoaded', function () {
    initializeNotifications();
    // Log to console that notification system is ready
    console.log('Notification system initialized and ready');
});

function initializeNotifications() {
    const notifications = document.querySelectorAll('.notification[data-auto-dismiss="true"]');
    
    notifications.forEach((notification) => {
        // Random duration between 4-5 seconds for variety
        const dismissDuration = 4000 + Math.random() * 1000;
        
        // Set the progress bar animation duration to match
        const progressBar = notification.querySelector('.notification-progress-bar');
        if (progressBar) {
            progressBar.style.animationDuration = dismissDuration + 'ms';
        }
        
        // Schedule auto-dismiss
        setTimeout(() => {
            dismissNotification(notification);
        }, dismissDuration);
    });
}

function dismissNotification(notification) {
    if (!notification) return;
    
    // Add slide-out animation class
    notification.classList.add('notification-slide-out');
    
    // Remove the notification from DOM after animation completes
    setTimeout(() => {
        notification.remove();
        
        // Remove container if empty
        const container = document.getElementById('notification-container');
        if (container && container.children.length === 0) {
            container.remove();
        }
    }, 400); // Match the slideOut animation duration
}

/**
 * Function to programmatically add notifications (useful for AJAX responses)
 * Usage: addNotification('Success message', 'success')
 */
function addNotification(message, type = 'info') {
    const container = getOrCreateNotificationContainer();
    
    const notification = document.createElement('div');
    notification.className = `notification notification-${type} notification-slide-in`;
    notification.setAttribute('role', 'alert');
    notification.setAttribute('data-auto-dismiss', 'true');
    
    let iconClass = 'fas fa-info-circle';
    if (type === 'success') {
        iconClass = 'fas fa-check-circle';
    } else if (type === 'error' || type === 'danger') {
        iconClass = 'fas fa-exclamation-circle';
    } else if (type === 'warning') {
        iconClass = 'fas fa-exclamation-triangle';
    }
    
    notification.innerHTML = `
        <div class="notification-content">
            <div class="notification-icon">
                <i class="${iconClass}"></i>
            </div>
            <div class="notification-message">${escapeHtml(message)}</div>
        </div>
        <div class="notification-progress-bar"></div>
    `;
    
    container.appendChild(notification);
    
    // Trigger animation
    setTimeout(() => {
        notification.classList.remove('notification-slide-in');
    }, 10);
    
    // Auto-dismiss
    const dismissDuration = 4000 + Math.random() * 1000;
    const progressBar = notification.querySelector('.notification-progress-bar');
    if (progressBar) {
        progressBar.style.animationDuration = dismissDuration + 'ms';
    }
    
    setTimeout(() => {
        dismissNotification(notification);
    }, dismissDuration);
}

/**
 * Helper function to get or create notification container
 */
function getOrCreateNotificationContainer() {
    let container = document.getElementById('notification-container');
    
    if (!container) {
        container = document.createElement('div');
        container.id = 'notification-container';
        container.className = 'notification-container';
        document.body.appendChild(container);
    }
    
    return container;
}

/**
 * Helper function to escape HTML special characters
 */
function escapeHtml(text) {
    const map = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#039;'
    };
    return text.replace(/[&<>"']/g, m => map[m]);
}

/**
 * Convenience functions for different notification types
 * These are the main global functions for use throughout the application
 */
window.notifySuccess = (message) => addNotification(message, 'success');
window.notifyError = (message) => addNotification(message, 'error');
window.notifyWarning = (message) => addNotification(message, 'warning');
window.notifyInfo = (message) => addNotification(message, 'info');

/**
 * AJAX Response Handler
 * Automatically show notifications from Django messages in AJAX responses
 * Usage: After AJAX call, parse response and call handleAjaxNotifications(data)
 */
function handleAjaxNotifications(responseData) {
    if (responseData.messages && Array.isArray(responseData.messages)) {
        responseData.messages.forEach(msg => {
            addNotification(msg.text, msg.type || 'info');
        });
    }
}
