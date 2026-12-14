# koti-watchdog

If the home controller stops checking in (no push to the `heartbeat` branch for 60 minutes), this
workflow switches the heat pump back to its own room thermostat at 20 °C through MELCloud, so a
crashed or powerless controller never leaves the house on a frozen flow temperature. The controller
takes over again by itself when it comes back.

Runs every 30 minutes on GitHub Actions (free for public repositories). Credentials are repository
secrets; nothing personal is stored here.
