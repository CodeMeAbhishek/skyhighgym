/**
 * Professional Notification System
 * Success/info auto-dismiss; error/warning stay longer (sticky) until dismissed.
 */

document.addEventListener('DOMContentLoaded', function () {
    initializeNotifications();
});

function isStickyNotification(notification) {
    if (!notification) return false;
    if (notification.getAttribute('data-auto-dismiss') === 'sticky') return true;
    return (
        notification.classList.contains('notification-error') ||
        notification.classList.contains('notification-danger') ||
        notification.classList.contains('notification-warning')
    );
}

function dismissDurationFor(notification) {
    if (isStickyNotification(notification)) {
        return 12000;
    }
    return 4500;
}

function initializeNotifications() {
    const notifications = document.querySelectorAll('#notification-container .notification');
    notifications.forEach((notification) => {
        wireNotification(notification);
    });
}

function wireNotification(notification) {
    if (!notification || notification.dataset.wired === '1') return;
    notification.dataset.wired = '1';

    const dismissBtn = notification.querySelector('.notification-dismiss');
    if (dismissBtn) {
        dismissBtn.addEventListener('click', function (e) {
            e.preventDefault();
            dismissNotification(notification);
        });
    }

    const sticky = isStickyNotification(notification);
    const dismissDuration = dismissDurationFor(notification);
    const progressBar = notification.querySelector('.notification-progress-bar');

    if (sticky) {
        notification.classList.add('notification-sticky');
        if (progressBar) {
            progressBar.style.animationDuration = dismissDuration + 'ms';
        }
        // Sticky toasts still auto-clear eventually, but give staff time to read.
        setTimeout(function () {
            dismissNotification(notification);
        }, dismissDuration);
        return;
    }

    if (notification.getAttribute('data-auto-dismiss') === 'true') {
        if (progressBar) {
            progressBar.style.animationDuration = dismissDuration + 'ms';
        }
        setTimeout(function () {
            dismissNotification(notification);
        }, dismissDuration);
    }
}

function dismissNotification(notification) {
    if (!notification || notification.dataset.dismissing === '1') return;
    notification.dataset.dismissing = '1';

    notification.classList.add('notification-slide-out');

    setTimeout(function () {
        notification.remove();
        const container = document.getElementById('notification-container');
        if (container && container.children.length === 0) {
            container.remove();
        }
    }, 400);
}

/**
 * Function to programmatically add notifications (useful for AJAX responses)
 * Usage: addNotification('Success message', 'success')
 */
function addNotification(message, type) {
    type = type || 'info';
    const container = getOrCreateNotificationContainer();

    const sticky = type === 'error' || type === 'danger' || type === 'warning';
    const notification = document.createElement('div');
    notification.className = 'notification notification-' + type + ' notification-slide-in';
    notification.setAttribute('role', 'alert');
    notification.setAttribute('data-auto-dismiss', sticky ? 'sticky' : 'true');
    notification.setAttribute('data-notification-type', type);

    let iconClass = 'fas fa-info-circle';
    if (type === 'success') {
        iconClass = 'fas fa-check-circle';
    } else if (type === 'error' || type === 'danger') {
        iconClass = 'fas fa-exclamation-circle';
    } else if (type === 'warning') {
        iconClass = 'fas fa-exclamation-triangle';
    }

    notification.innerHTML =
        '<div class="notification-content">' +
        '<div class="notification-icon"><i class="' +
        iconClass +
        '"></i></div>' +
        '<div class="notification-message">' +
        escapeHtml(message) +
        '</div>' +
        '</div>' +
        '<button type="button" class="notification-dismiss" aria-label="Dismiss notification">' +
        '<i class="fas fa-times" aria-hidden="true"></i>' +
        '</button>' +
        '<div class="notification-progress-bar"></div>';

    container.appendChild(notification);
    wireNotification(notification);
}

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

function escapeHtml(text) {
    const map = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#039;',
    };
    return String(text).replace(/[&<>"']/g, function (m) {
        return map[m];
    });
}

window.notifySuccess = function (message) {
    addNotification(message, 'success');
};
window.notifyError = function (message) {
    addNotification(message, 'error');
};
window.notifyWarning = function (message) {
    addNotification(message, 'warning');
};
window.notifyInfo = function (message) {
    addNotification(message, 'info');
};

function handleAjaxNotifications(responseData) {
    if (responseData.messages && Array.isArray(responseData.messages)) {
        responseData.messages.forEach(function (msg) {
            addNotification(msg.text, msg.type || 'info');
        });
    }
}
