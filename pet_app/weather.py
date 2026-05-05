import json
import queue
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime


@dataclass
class LocationInfo:
    city: str
    address: str
    latitude: float
    longitude: float


class LocationWeatherService:
    def __init__(self):
        self.location = None
        self.weather = None
        self.error = None
        self.ready = False
        self.refreshing = False
        self._lock = threading.Lock()

    def refresh_async(self):
        with self._lock:
            if self.refreshing:
                return False
            self.refreshing = True
        thread = threading.Thread(target=self.refresh, daemon=True)
        thread.start()
        return True

    def refresh(self, clear_on_error=False):
        with self._lock:
            self.refreshing = True
        try:
            location = self.fetch_location()
            weather = self.fetch_weather(location)
            with self._lock:
                self.location = location
                self.weather = weather
                self.error = None
                self.ready = True
        except Exception as exc:
            with self._lock:
                if clear_on_error:
                    self.location = None
                    self.weather = None
                self.error = str(exc)
                self.ready = True
        finally:
            with self._lock:
                self.refreshing = False

    def snapshot(self):
        with self._lock:
            return self.location, self.weather, self.error, self.ready, self.refreshing

    def fetch_location(self):
        providers = [
            self.fetch_location_from_ip_api,
            self.fetch_location_from_ipapi,
            self.fetch_location_from_ipwhois,
        ]
        return self.first_success(providers, "定位失败，请检查网络")

    def fetch_location_from_ip_api(self):
        data = get_json(
            "http://ip-api.com/json/?fields=status,message,country,regionName,city,lat,lon&lang=zh-CN",
            timeout=6,
        )
        if data.get("status") != "success":
            raise RuntimeError(f"定位服务 ip-api 返回失败：{data.get('message') or '未知错误'}")
        return build_location_info(
            country=data.get("country"),
            region=data.get("regionName"),
            city=data.get("city"),
            latitude=data.get("lat"),
            longitude=data.get("lon"),
            provider_name="ip-api",
        )

    def fetch_location_from_ipapi(self):
        data = get_json("https://ipapi.co/json/", timeout=6)
        return build_location_info(
            country=data.get("country_name"),
            region=data.get("region"),
            city=data.get("city"),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            provider_name="ipapi",
        )

    def fetch_location_from_ipwhois(self):
        data = get_json("https://ipwhois.app/json/", timeout=6)
        if not data.get("success", True):
            raise RuntimeError(f"定位服务 ipwhois 返回失败：{data.get('message') or '未知错误'}")
        return build_location_info(
            country=data.get("country"),
            region=data.get("region"),
            city=data.get("city"),
            latitude=data.get("latitude"),
            longitude=data.get("longitude"),
            provider_name="ipwhois",
        )

    def fetch_weather(self, location):
        providers = [
            self.fetch_weather_from_open_meteo,
            self.fetch_weather_from_met_no,
            self.fetch_weather_from_wttr,
        ]
        return self.first_success(
            [lambda provider=provider: provider(location) for provider in providers],
            "天气服务暂时不可用",
        )

    def first_success(self, providers, error_message):
        result_queue = queue.Queue()
        finished = threading.Event()

        def worker(provider):
            try:
                result = provider()
            except Exception as exc:
                result_queue.put((False, exc))
                return
            if not finished.is_set():
                result_queue.put((True, result))

        for provider in providers:
            threading.Thread(target=worker, args=(provider,), daemon=True).start()

        errors = []
        for _ in providers:
            ok, result = result_queue.get()
            if ok:
                finished.set()
                return result
            errors.append(str(result))
        detail = "；".join(error for error in errors if error)
        raise RuntimeError(f"{error_message}：{detail}" if detail else error_message)

    def fetch_weather_from_open_meteo(self, location):
        params = urllib.parse.urlencode(
            {
                "latitude": location.latitude,
                "longitude": location.longitude,
                "current": "temperature_2m,weather_code",
                "daily": "sunset",
                "timezone": "auto",
            }
        )
        data = get_json(f"https://api.open-meteo.com/v1/forecast?{params}", timeout=8)
        current = data.get("current", {})
        daily = data.get("daily", {})
        sunsets = daily.get("sunset") or []
        if current.get("temperature_2m") is None and current.get("weather_code") is None:
            raise RuntimeError("open-meteo missing current weather")
        return {
            "temperature": current.get("temperature_2m"),
            "weather_code": current.get("weather_code"),
            "weather_text": weather_text(current.get("weather_code")),
            "sunset": sunsets[0] if sunsets else None,
        }

    def fetch_weather_from_met_no(self, location):
        params = urllib.parse.urlencode(
            {
                "lat": location.latitude,
                "lon": location.longitude,
            }
        )
        data = get_json(
            f"https://api.met.no/weatherapi/locationforecast/2.0/compact?{params}",
            timeout=8,
            headers={"User-Agent": "77-desktop-pet/1.0 contact@example.com"},
        )
        series = ((data.get("properties") or {}).get("timeseries") or [])
        first = series[0] if series else {}
        instant = (((first.get("data") or {}).get("instant") or {}).get("details") or {})
        summary = ((((first.get("data") or {}).get("next_1_hours") or {}).get("summary") or {}))
        symbol = summary.get("symbol_code")
        temperature = instant.get("air_temperature")
        if temperature is None and not symbol:
            raise RuntimeError("met.no missing current weather")
        return {
            "temperature": temperature,
            "weather_code": None,
            "weather_text": met_no_weather_text(symbol),
            "sunset": None,
        }

    def fetch_weather_from_wttr(self, location):
        data = get_json(
            f"https://wttr.in/{location.city}?format=j1",
            timeout=8,
        )
        current = (data.get("current_condition") or [{}])[0]
        weather_days = data.get("weather") or [{}]
        astronomy = (weather_days[0].get("astronomy") or [{}])[0]
        temperature = current.get("temp_C")
        description = (((current.get("weatherDesc") or [{}])[0]).get("value"))
        if temperature is None and not description:
            raise RuntimeError("wttr.in missing current weather")
        sunset = astronomy.get("sunset")
        return {
            "temperature": float(temperature) if temperature not in (None, "") else None,
            "weather_code": None,
            "weather_text": description or "天气变化中",
            "sunset": wttr_sunset_to_iso(sunset),
        }


def get_json(url, timeout=8, headers=None):
    request_headers = {"User-Agent": "77-desktop-pet/1.0"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, headers=request_headers)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def build_location_info(country, region, city, latitude, longitude, provider_name):
    city = city or region or "当前位置"
    country = normalize_zh_place(country)
    region = normalize_zh_place(region)
    city = normalize_zh_place(city)
    if city and contains_cjk(city) and region and not contains_cjk(region):
        region = None
    address_parts = [country, region, city]
    address = " ".join(dict.fromkeys(part for part in address_parts if part))
    if latitude in (None, "") or longitude in (None, ""):
        raise RuntimeError(f"定位服务 {provider_name} 没有返回经纬度")
    return LocationInfo(
        city=city,
        address=address or city,
        latitude=float(latitude),
        longitude=float(longitude),
    )


def contains_cjk(text):
    if not text:
        return False
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def normalize_zh_place(text):
    if not text:
        return text
    replacements = {
        "Tokyo": "东京",
        "Japan": "日本",
    }
    return replacements.get(text, text)


def met_no_weather_text(symbol):
    if not symbol:
        return "天气变化中"
    text = symbol.replace("_", " ").replace("day", "").replace("night", "").strip()
    mapping = {
        "clearsky": "晴",
        "fair": "晴间多云",
        "partlycloudy": "多云",
        "cloudy": "阴",
        "lightrain": "小雨",
        "rain": "下雨",
        "heavyrain": "大雨",
        "fog": "有雾",
        "snow": "下雪",
        "heavysnow": "大雪",
        "sleet": "雨夹雪",
    }
    compact = text.replace(" ", "")
    return mapping.get(compact, "天气变化中")


def wttr_sunset_to_iso(value):
    if not value:
        return None
    try:
        sunset = datetime.strptime(value.strip(), "%I:%M %p").time()
        now = datetime.now().date().isoformat()
        return f"{now}T{sunset.strftime('%H:%M')}"
    except ValueError:
        return None


def weather_text(code):
    if code is None:
        return "天气不错"
    code = int(code)
    if code == 0:
        return "晴"
    if code in {1, 2, 3}:
        return "多云"
    if code in {45, 48}:
        return "有雾"
    if code in {51, 53, 55, 56, 57}:
        return "毛毛雨"
    if code in {61, 63, 65, 66, 67, 80, 81, 82}:
        return "下雨"
    if code in {71, 73, 75, 77, 85, 86}:
        return "下雪"
    if code in {95, 96, 99}:
        return "雷雨"
    return "天气变化中"


def weather_advice(code):
    if code is None:
        return "适合按自己的节奏安排"
    code = int(code)
    if code == 0:
        return "适合出去晒太阳"
    if code in {1, 2, 3}:
        return "适合散步，出门前看看云"
    if code in {45, 48}:
        return "适合慢一点出门，路上注意能见度"
    if code in {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}:
        return "适合带伞，路上别着急"
    if code in {71, 73, 75, 77, 85, 86}:
        return "适合穿暖一点，注意防滑"
    if code in {95, 96, 99}:
        return "适合待在安全的地方，少出门"
    return "适合留意天气变化"


def parse_sunset_time(sunset):
    if not sunset:
        return None
    try:
        return datetime.fromisoformat(sunset).time().replace(second=0, microsecond=0)
    except ValueError:
        return None
