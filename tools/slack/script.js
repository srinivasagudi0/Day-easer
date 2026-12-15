const unreadNo = document.getElementById("unreadNo");
const dmNo = document.getElementById("dmNo");
const dmSummary = document.getElementById("dmSummary");

async function getHome() {
    try {
        const response = await fetch("http://127.0.0.1:5000/api/inbox/review");
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        const data = await response.json();

        unreadNo.textContent = data.unread_count;
        dmNo.textContent = data.dm_count;
        dmSummary.textContent = data.direct_message_summary;

    } catch (error) {
        console.error(error);
        dmSummary.textContent = "Failed to load inbox.";
    }
}

getHome();

function ref