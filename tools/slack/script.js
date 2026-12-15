const unreadNo = document.getElementById("unreadNo");
const dmNo = document.getElementById("dmNo");
const dmSummary = document.getElementById("dmSummary");

async function getHome() {
    try {
        const response = await fetch(
            "http://127.0.0.1:5000/api/inbox/review"
        );

        const data = await response.json();

        if (data.loading) {
            unreadNo.textContent = "...";
            dmNo.textContent = "...";
            dmSummary.textContent = "Scanning Slack...";
            setTimeout(getHome, 5000);
            return;
        }

        if (!response.ok) {
            throw new Error(data.error || `HTTP ${response.status}`);
        }

        unreadNo.textContent = data.unread_count;
        dmNo.textContent = data.dm_count;
        dmSummary.textContent = data.direct_message_summary;

    } catch (error) {
        console.error(error);
        dmSummary.textContent = "Failed to load inbox.";
    }
}

getHome();
getHome();
