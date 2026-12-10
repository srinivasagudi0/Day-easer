function checkHealth() {
    try {
        fetch('http://127.0.0.1:5000/api/health').then(response => {
            if (response.ok) {
                console.log('Health check passed');
            } else {
                console.error('Health check failed');
            }
        });
    } catch (error) {
        console.error('Error occurred during health check:', error);
    }
}