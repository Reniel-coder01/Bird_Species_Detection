/**
 * Statistics Page Functions
 * Handles loading, displaying, and managing monthly bird detection statistics
 */

// Initialize the stats page on page load or immediately if DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function() {
        initializeStatsPage();
    });
} else {
    // DOM is already loaded, initialize immediately
    setTimeout(initializeStatsPage, 100);
}

/**
 * Initialize the stats page with default values
 */
function initializeStatsPage() {
    try {
        setCurrentMonth();
        // Auto-load stats after ensuring DOM is fully ready
        setTimeout(() => {
            loadStats();
        }, 300);
    } catch (error) {
        console.error('Error initializing stats page:', error);
    }
}

/**
 * Set the month input to the current month
 */
function setCurrentMonth() {
    const today = new Date();
    const year = today.getFullYear();
    const month = String(today.getMonth() + 1).padStart(2, '0');
    const monthValue = `${year}-${month}`;
    document.getElementById('monthSelect').value = monthValue;
}

/**
 * Load statistics for the selected month
 */
async function loadStats() {
    const month = document.getElementById('monthSelect').value;
    
    if (!month) {
        console.warn('No month selected');
        showNotification('Please select a month', 'error');
        return;
    }

    try {
        console.log('Loading stats for month:', month);
        // Show loading state
        showLoadingState(true);

        // Parse the month value (format: YYYY-MM)
        const [year, monthNum] = month.split('-');
        
        // Fetch statistics from the server API
        const response = await fetch('/api/stats', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                year: parseInt(year),
                month: parseInt(monthNum)
            })
        });

        console.log('API response status:', response.status);

        if (!response.ok) {
            const error = await response.json();
            throw new Error(error.error || `HTTP error! status: ${response.status}`);
        }

        const data = await response.json();
        console.log('Stats data received:', data);

        // Update the UI with fetched data
        updateStatsDisplay(data);
        showNotification('Statistics loaded successfully', 'success');
        showLoadingState(false);

    } catch (error) {
        console.error('Error loading statistics:', error);
        showNotification('Failed to load statistics: ' + error.message, 'error');
        showLoadingState(false);
    }
}

/**
 * Update the stats display with data
 * @param {Object} data - Statistics data object
 */
function updateStatsDisplay(data) {
    console.log('Updating stats display with data:', data);
    
    // Update total detections
    updateStatCard('total-detections', data.totalDetections || 0);
    
    // Update unique species count
    updateStatCard('unique-species', data.uniqueSpecies || 0);
    
    // Update peak activity time
    updatePeakActivityTime(data.peakActivityTime || 'N/A');
}

/**
 * Update an individual stat card
 * @param {string} cardClass - CSS class of the stat card
 * @param {number} value - Value to display
 */
function updateStatCard(cardClass, value) {
    console.log(`Updating card .${cardClass} with value:`, value);
    const card = document.querySelector(`.stat-card.${cardClass}`);
    if (card) {
        const numberElement = card.querySelector('.stat-number');
        if (numberElement) {
            console.log(`Found number element, current value: ${numberElement.textContent}, new value: ${value}`);
            // Animate the number change
            animateNumberChange(numberElement, parseInt(numberElement.textContent) || 0, value);
        } else {
            console.warn(`No .stat-number found in .stat-card.${cardClass}`);
        }
    } else {
        console.warn(`No element found with selector: .stat-card.${cardClass}`);
    }
}

/**
 * Update the peak activity time display
 * @param {string} peakTime - Peak activity time
 */
function updatePeakActivityTime(peakTime) {
    const card = document.querySelector('.stat-card.peak-time');
    if (card) {
        const textElement = card.querySelector('.stat-text');
        if (textElement) {
            textElement.textContent = peakTime;
        }
    }
}

/**
 * Animate number changes with a smooth transition
 * @param {HTMLElement} element - Element to update
 * @param {number} fromValue - Starting value
 * @param {number} toValue - Ending value
 */
function animateNumberChange(element, fromValue, toValue) {
    const duration = 500; // ms
    const startTime = performance.now();
    const difference = toValue - fromValue;

    function updateValue(currentTime) {
        const elapsed = currentTime - startTime;
        const progress = Math.min(elapsed / duration, 1);
        const currentValue = Math.floor(fromValue + difference * progress);
        element.textContent = currentValue;

        if (progress < 1) {
            requestAnimationFrame(updateValue);
        }
    }

    requestAnimationFrame(updateValue);
}

/**
 * Show or hide loading state
 * @param {boolean} isLoading - Whether to show loading state
 */
function showLoadingState(isLoading) {
    const button = document.querySelector('.month-picker button');
    if (button) {
        if (isLoading) {
            button.disabled = true;
            button.textContent = 'Loading...';
        } else {
            button.disabled = false;
            button.textContent = 'View Stats';
        }
    }
}

/**
 * Show a notification to the user
 * @param {string} message - Message to display
 * @param {string} type - Notification type ('success', 'error', 'info')
 */
function showNotification(message, type = 'info') {
    console.log(`[${type.toUpperCase()}] ${message}`);
    
    // Create notification element if it doesn't exist
    let notification = document.getElementById('notification');
    if (!notification) {
        notification = document.createElement('div');
        notification.id = 'notification';
        notification.style.cssText = `
            position: fixed;
            top: 20px;
            right: 20px;
            padding: 15px 20px;
            border-radius: 4px;
            color: white;
            z-index: 1000;
            animation: slideIn 0.3s ease-in-out;
        `;
        document.body.appendChild(notification);
    }

    // Set notification styling based on type
    const styles = {
        success: 'background-color: #27ae60;',
        error: 'background-color: #e74c3c;',
        info: 'background-color: #3498db;'
    };

    notification.style.cssText += styles[type] || styles.info;
    notification.textContent = message;
    notification.style.display = 'block';

    // Auto-hide after 3 seconds
    setTimeout(() => {
        notification.style.display = 'none';
    }, 3000);
}

/**
 * Get date range for the selected month
 * @returns {Object} Object with startDate and endDate
 */
function getMonthDateRange() {
    const month = document.getElementById('monthSelect').value;
    
    if (!month) {
        return null;
    }

    const [year, monthNum] = month.split('-');
    const startDate = new Date(year, parseInt(monthNum) - 1, 1);
    const endDate = new Date(year, parseInt(monthNum), 0);

    return {
        startDate: startDate.toISOString().split('T')[0],
        endDate: endDate.toISOString().split('T')[0]
    };
}

/**
 * Refresh statistics (reload current month's data)
 */
function refreshStats() {
    loadStats();
}

/**
 * Navigate to previous month
 */
function previousMonth() {
    const monthInput = document.getElementById('monthSelect');
    const currentValue = monthInput.value;
    
    if (!currentValue) {
        setCurrentMonth();
        return;
    }

    const [year, month] = currentValue.split('-');
    let prevMonth = parseInt(month) - 1;
    let prevYear = parseInt(year);

    if (prevMonth < 1) {
        prevMonth = 12;
        prevYear--;
    }

    monthInput.value = `${prevYear}-${String(prevMonth).padStart(2, '0')}`;
    loadStats();
}

/**
 * Navigate to next month
 */
function nextMonth() {
    const monthInput = document.getElementById('monthSelect');
    const currentValue = monthInput.value;
    
    if (!currentValue) {
        setCurrentMonth();
        return;
    }

    const [year, month] = currentValue.split('-');
    let nextMonth = parseInt(month) + 1;
    let nextYear = parseInt(year);

    if (nextMonth > 12) {
        nextMonth = 1;
        nextYear++;
    }

    monthInput.value = `${nextYear}-${String(nextMonth).padStart(2, '0')}`;
    loadStats();
}

// Export core functions to window so when scripts are executed as modules
// the UI `onclick` attributes (which expect global functions) still work.
window.initializeStatsPage = initializeStatsPage;
window.setCurrentMonth = setCurrentMonth;
window.loadStats = loadStats;
window.refreshStats = refreshStats;
window.previousMonth = previousMonth;
window.nextMonth = nextMonth;
