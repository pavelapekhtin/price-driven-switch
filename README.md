# Price-Driven Switch

## Description

A smart home automation package that controls appliances based on real-time electricity spot prices. Currently supports Tibber for price data and includes Norwegian grid rent calculations.

![Price-Driven Switch Dashboard](Screen.png)



### Key Features

- **Real-time Price Control**: Provide RESTful api for controlling your devices based on electricity price using the smart home solution of your choice.
- **Even Hour Distribution**: Spreads operating hours throughout the day instead of clustering them, preventing all appliances from running consecutively during cheapest hours
- **Grid Rent Integration**: Supports Norwegian grid rent model with configurable rates for different seasons and time periods
- **Power Limiting**: Monitors total power consumption and automatically turns off low-priority appliances when exceeding limits, preventing you to go into the next price bracket with the grid provider. (Requires Tibber Pulse meter for real-time power draw monitoring)
- **Web Interface**: User-friendly Streamlit-based configuration interface
- **Docker Support**: Easy deployment with Docker and docker-compose

### Supported Price Providers

- **Tibber Spot Prices**: Real-time electricity prices from Tibber API
- **Norgespris Fixed Rate**: Norwegian fixed-price electricity model as an alternative to spot prices
- **Grid Rent**: Norwegian grid usage price model (default rates from BKK)


## Installation

### Docker (Recommended)

1. **Prerequisites**: Install [Docker](https://docs.docker.com/get-docker/) and docker-compose

2. **Quick Start**:
   ```bash
   # Download the docker-compose.yml file
   wget https://raw.githubusercontent.com/pavelapekhtin/price-driven-switch/main/docker-compose.yml

   # Start the container
   docker-compose up -d
   ```

3. **Custom Configuration**: Edit `docker-compose.yml` to change timezone (default: Europe/Oslo)

Tested to work on arm64 and amd64 architectures, if you want to run it on a different architecture you will have to build the image yourself, for this clone the repository, navigate to the repository folder in the terminal and run ```docker compose -f docker-compose.dev.yml up -d```. This will build the containers from local files.

### Local Installation

1. **Clone and Install**:
   ```bash
   git clone https://github.com/pavelapekhtin/price-driven-switch.git
   cd price-driven-switch
   pip install -e .
   ```

2. **Start Services**:
   ```bash
   # Web interface
   streamlit run price_driven_switch/frontend/1_📊_Dashboard.py

   # API server
   uvicorn price_driven_switch.api.main:app --reload --port 8080
   ```

## Configuration

### Initial Setup

1. **Access Web Interface**: Navigate to `http://localhost` (Docker) or `http://localhost:8501` (local)
   - **New web UI (preview)**: the Docker image also serves the new UI from the API port, `http://localhost:8080/`. The Streamlit UI stays on `:8501` during the transition.
   - **Behind your own reverse proxy**: point the proxy at port 8080, at the root or at a subpath with the prefix stripped (for example `location /tibber/ { proxy_pass http://<app-host>:8080/; }` in nginx). The UI uses relative asset and API URLs, so it works under any prefix; open it with the trailing slash (`/tibber/`). Moving from Streamlit to the new UI is changing the proxied port from 8501 to 8080, and rolling back is the reverse.
2. **Add Tibber Token**: Get your token from [Tibber Developer Settings](https://developer.tibber.com/settings/accesstoken)
3. **Configure Appliances**: Add and configure your appliances in the Settings page

### Appliance Configuration

Each appliance can be configured with:
- **Name**: Descriptive name for the appliance
- **Power Draw**: Power consumption in kW
- **Priority**: Priority level (1 = highest, used for power limiting)
- **Setpoint**: Price threshold for switching (0.0 - 1.0, representing 0-24 hours)

**How Setpoints Work:**
The system uses a binary tree traversal algorithm to evenly spread operating hours throughout the day. For example, if you set a setpoint of 0.5 (12 hours), instead of running during the 12 cheapest consecutive hours, the appliance will run during 12 hours that are distributed across the day. This prevents all appliances from clustering during the same cheap hours and helps balance your overall power consumption.

**Modes:** each appliance runs in one of two modes (`Mode` in `settings.toml`; files without it keep working as `price_limit`):
- `price_limit` (default): the Setpoint rule above.
- `cheapest_hours`: on for `HoursPerDay` hours (1-24) of each calendar day, chosen over the day's total prices (energy plus grid rent); Setpoint is ignored. `Spread` (0-1, default 0.5) limits the longest break between on-hours, counting the break across midnight: 0 means simply the cheapest hours, 1 means evenly spread, as cheaply as that allows. Ties go to the earlier hour. Power limiting trims both modes by priority.

**Day/night hour limits** (optional, both modes): `DayMinHours`, `DayMaxHours`, `NightMinHours`, `NightMaxHours` guarantee or cap on-hours in each window. The night window is the grid-rent tariff's night hours for that date (e.g. 22-06, or 20-08 in a newer period); the day window is the rest. Weekends charge the night rate but do not move the windows. Leaving a key out means no limit.
- `cheapest_hours`: the minimums are met first, then the remaining hours up to `HoursPerDay` are the cheapest that keep within the maximums, solved exactly. With any limit set, `Spread` applies inside each window instead of across the whole day. If the minimums add up to more than `HoursPerDay` the minimums win; if the maximums cannot reach it the maximums win. Both cases, and a minimum larger than its window, are reported as warnings in the UI API and the `[SCHEDULE]` log line.
- `price_limit`: after the Setpoint rule, the cheapest off-hours of a window are added to meet its minimum and its most expensive on-hours dropped to meet its maximum.

```toml
[Appliances."Water Heater"]
Power = 2.0
Priority = 1
Setpoint = 0.5
Mode = "cheapest_hours"
HoursPerDay = 6
Spread = 0.5
DayMinHours = 2   # at least 2 of the 6 hours in the day window
NightMaxHours = 4 # at most 4 at night
```

**Stagger appliances** (optional, default off): scheduled one by one, `cheapest_hours` appliances all pick the same cheapest hours. With `Stagger = true` in `[Settings]` they are scheduled together: the highest `Priority` number picks first, and the others avoid hours where they would push the planned load (their own power, `price_limit` appliances' expected hours and manual overrides) above the power budget minus `BaselineKw` (untracked load, default 0). Hours whose prices are within `StaggerTolerance` (a share of the day's price range, default 0.05) count as equally cheap, so on flat-price days (Norgespris) the appliances take turns. Hours per day and day/night limits are always kept; when the budget cannot be kept the schedule still runs and warns `over_cap`. Power limiting still runs last. `price_limit` appliances are never moved.

```toml
[Settings]
Stagger = true
StaggerTolerance = 0.05
BaselineKw = 0.5
```

### Grid Rent Settings

Configure Norwegian grid rent rates:
- **Include Grid Rent**: Enable/disable grid rent calculations
- **Base tariff**: Day/night rates for January-March and April-December, night 22:00-06:00. Applies to dates before the first dated period.
- **Dated tariff periods**: Each period has a valid-from date, its own night window (for example 20:00-08:00) and day/night rates per season; it applies from that date until the next period starts. Use the same rates in both seasons if your tariff has no seasonal split. Weekends and Norwegian holidays use the night rate all day in every period.
- Enter rates in øre/kWh **including VAT and taxes** (the same basis as the Tibber price they are added to).

Settings in `settings.toml` (an older flat file without `Periods` keeps working as the base tariff):

```toml
[Settings.GridRent.JanMar]
Day = 50.94
Night = 38.21

[Settings.GridRent.AprDec]
Day = 59.86
Night = 47.13

[[Settings.GridRent.Periods]]
ValidFrom = "2027-01-01"
NightStart = 20
NightEnd = 8
JanMar = { Day = 60.0, Night = 30.0 }
AprDec = { Day = 60.0, Night = 30.0 }
```

The Dashboard and Status pages show which tariff applies today and tomorrow.

### Norgespris Settings

Configure Norwegian fixed-price electricity:
- **Use Norgespris**: Enable fixed-price mode instead of Tibber spot prices
- **Fixed Rate**: Set your Norgespris rate in øre/kWh (e.g., 50.0 øre/kWh with VAT, 40.0 øre/kWh without VAT)
- **Grid Rent Compatibility**: Works seamlessly with grid rent - fixed price + time-varying grid rent

### Power Limiting

Set a maximum power limit to prevent exceeding your connection capacity:
- **Power Limit**: Maximum total power draw in kW
- **Automatic Control**: System automatically turns off low-priority appliances when limit is exceeded
- **Disable**: Set limit to 0 to disable this feature

### Consumption History

The service keeps a local history of your household's power use, so typical and peak consumption by weekday and hour can be shown and used to tune the power limit and appliance settings. It stores, per hour:
- whole-home consumption from Tibber (backfilled once, then refreshed daily);
- what the service decided for each appliance (after manual overrides and power limiting);
- the highest and average realtime power reading, when the realtime subscription is connected.

The data lives in `config/history.sqlite3`, inside the config volume, so it survives container restarts and image updates. It never leaves your machine and is never part of the image. Two settings in `settings.toml` control it:

```toml
[Settings]
HistoryRecording = true        # false: record nothing and make no history calls to Tibber
HistoryRetentionMonths = 13    # rows older than this are deleted daily
```

Turning recording off keeps what is already stored; delete `config/history.sqlite3` to remove it. Read-only endpoints: `GET /api/ui/history/status`, `/api/ui/history/profile?series=whole|baseline&days=90` (median, 90th/95th percentile and max kW per weekday and hour) and `/api/ui/history/peaks?months=13&top=3` (the highest hour of the top days per month).

## API Usage

### Get Appliance States

```http
GET http://your-server-address/api/
```

**Response**:
```json
{
    "Boiler 1": 1,
    "Boiler 2": 0,
    "Bathroom Floor": 1
}
```

### Integration Examples

#### Homebridge with homebridge-http-switch plugin

You can set up Homebrige to show an on/off switch in HomeKit and build an automation off it (if this switch is on, then turn the boiler on, etc). Below is the config example for setting up a switch that would report the on/off command from this package.

Install the [homebridge-http-switch](https://github.com/homebridge-plugins/homebridge-http-switch) plugin:

Configure your `config.json` to create switches for each appliance,

```json
"accessories": [
        {
            "accessory": "HTTP-SWITCH",
            "name": "Boiler R API State",
            "serialNumber": "BR001",
            "switchType": "stateful",
            "onUrl": {
                "url": "http://192.168.10.192/api/",
                "method": "POST",
                "body": {
                    "Boiler R": 1,
                    "Boiler L": 0,
                    "Floor": 0
                },
                "headers": {
                    "Content-Type": "application/json"
                }
            },
            "offUrl": {
                "url": "http://192.168.10.192/api/",
                "method": "POST",
                "body": {
                    "Boiler R": 0,
                    "Boiler L": 0,
                    "Floor": 0
                },
                "headers": {
                    "Content-Type": "application/json"
                }
            },
            "statusUrl": {
                "url": "http://192.168.10.192/api/",
                "method": "GET",
                "headers": {
                    "Content-Type": "application/json"
                }
            },
            "statusPattern": "\"Boiler R\":\\s*1",
            "pullInterval": 5000
        },
]
```

**Configuration Options:**
- `name`: Display name in HomeKit
- `switchType`: Use "stateful" for appliances that can be on/off


## Troubleshooting

### Common Issues

1. **Price Graphs Show Wrong Currency**: Currently displays Øre/kWh (Norwegian format)
2. **Setpoint Slider Issues**: Try refreshing the page if sliders don't save properly
3. **Timezone Issues**: Change timezone in docker-compose.yml file: `TZ=Europe/Oslo`

### Logs

Check container logs for debugging:
```bash
docker-compose logs -f price-driven-switch
```

## Development

### Project Structure

```
price_driven_switch/
├── backend/           # Core logic and API
│   ├── configuration.py  # Settings management
│   ├── history_store.py  # Consumption history (SQLite in the config volume)
│   ├── grid_rent.py      # Grid rent calculations
│   ├── switch_logic.py   # Appliance control logic
│   └── tibber_connection.py  # Tibber API integration
├── frontend/          # Streamlit web interface
├── config/           # Configuration files
└── tests/            # Test suite
```

### Running Tests

```bash
# Run all tests
pytest

# Run specific test categories
pytest tests/unit/
pytest tests/integration/
pytest tests/acceptance/
```

### Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Add tests for new functionality
5. Ensure all checks pass: `ruff check && mypy . && pytest`
6. Submit a pull request

Please not that grid rent model features were vibe-coded, so code is a bit messy in those places and containes unneeded comments.

## Roadmap

### Completed ✅
- [x] Rework setpoints and appliances value saving
- [x] Add support for limiting the hourly load
- [x] Grid rent integration with Norwegian pricing model
- [x] Comprehensive holiday detection (Easter, Pentecost, etc.)
- [x] Automatic settings validation and migration
- [x] Add Norgespris support

### Planned 🚧
- [ ] Allow to switch even hour distribution on and off
- [ ] Add currency selection to settings page
- [ ] Fix cutoff line colors behaviour
- [ ] Add timezone selection to settings page
- [ ] Support for additional price providers

## License

[Add your license information here]

## Support

For issues and questions:
- [GitHub Issues](https://github.com/pavelapekhtin/price-driven-switch/issues)

---

**Note**: This application is designed for Norwegian electricity markets but can be adapted for other regions by modifying the grid rent calculations and holiday detection.
