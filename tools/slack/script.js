const unreadNo = document.getElementById("unreadNo");
const dmNo = document.getElementById("dmNo");
const dmSummary = document.getElementById("dmSummary");

function getHome() {
    try {
        fetch('http://127.0.0.1:5000/api/inbox/overview').then(response => {
            if (!response.ok) {
                throw new Error('Network response was not ok');
            }
            response.json().then(data => {
                unreadNo.textContent = data.unread_count;
                dmNo.textContent = data.dm_count;
                dmSummary.textContent = data.direct_messages_summary;
            });
        });
    } catch (error) {
        console.error('Error occurred during health check:', error);
    }
}