function checkHealth() {
    fetch('http://127.0.0.1:5000/').then(response => {
        if (response.ok) {
            console.log('Health check passed');
        } else {
            console.error('Health check failed');
        }
    });
}