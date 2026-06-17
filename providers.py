"""
Data providers behind one interface.

The engine consumes a normalized OHLC DataFrame and never knows the source -
swap providers via DATA_PROVIDER in .env, or pass a name to get_provider().
This is the abstraction that de-risks the Mexico/OANDA region question: if the
OANDA token won't issue, change one env var and nothing downstream cares.

Normalized columns: time (UTC, tz-aware), open, high, low, close, volume.
"""
from abc import ABC, abstractmethod
import pandas as pd
import requests
import config


class DataProvider(ABC):
    name = "base"

    @abstractmethod
    def get_candles(self, asset_key: str, count: int = None) -> pd.DataFrame:
        ...

    @staticmethod
    def _frame(rows):
        df = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close", "volume"])
        for c in ["open", "high", "low", "close", "volume"]:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["time"] = pd.to_datetime(df["time"], utc=True)
        return (df.dropna(subset=["open", "high", "low", "close"])
                  .sort_values("time").reset_index(drop=True))


class TwelveDataProvider(DataProvider):
    name = "twelvedata"
    BASE = "https://api.twelvedata.com/time_series"

    def get_candles(self, asset_key, count=None):
        count = count or config.PARAMS["fetch_count"]
        sym = config.ASSETS[asset_key]["twelvedata"]
        params = {"symbol": sym, "interval": config.GRANULARITY,
                  "outputsize": count, "apikey": config.TWELVEDATA_API_KEY,
                  "format": "JSON"}
        r = requests.get(self.BASE, params=params, timeout=20).json()
        if str(r.get("status")) == "error":
            raise RuntimeError(f"TwelveData error for {sym}: {r.get('message')}")
        rows = [(v["datetime"], v["open"], v["high"], v["low"], v["close"], v.get("volume", 0))
                for v in r.get("values", [])]
        return self._frame(rows)


class OandaProvider(DataProvider):
    name = "oanda"

    def __init__(self):
        host = ("api-fxpractice.oanda.com" if config.OANDA_ENV == "practice"
                else "api-fxtrade.oanda.com")
        self.base = f"https://{host}/v3/instruments"
        self.headers = {"Authorization": f"Bearer {config.OANDA_API_TOKEN}"}

    def get_candles(self, asset_key, count=None):
        count = count or config.PARAMS["fetch_count"]
        instr = config.ASSETS[asset_key]["oanda"]
        url = f"{self.base}/{instr}/candles"
        params = {"granularity": "M15", "count": count, "price": "M"}
        r = requests.get(url, headers=self.headers, params=params, timeout=20)
        r.raise_for_status()
        rows = [(c["time"], c["mid"]["o"], c["mid"]["h"], c["mid"]["l"], c["mid"]["c"],
                 c.get("volume", 0))
                for c in r.json().get("candles", []) if c.get("complete", True)]
        return self._frame(rows)


class YFinanceProvider(DataProvider):
    name = "yfinance"

    def get_candles(self, asset_key, count=None):
        import yfinance as yf
        count = count or config.PARAMS["fetch_count"]
        ticker = config.ASSETS[asset_key]["yfinance"]
        df = yf.download(ticker, period="1mo", interval="15m",
                         progress=False, auto_adjust=False)
        if df is None or df.empty:
            raise RuntimeError(f"yfinance returned no data for {ticker}")
        if isinstance(df.columns, pd.MultiIndex):       # single-ticker MultiIndex
            df.columns = [c[0] for c in df.columns]
        df = df.reset_index()
        tcol = "Datetime" if "Datetime" in df.columns else df.columns[0]
        vol = df["Volume"] if "Volume" in df.columns else pd.Series([0] * len(df))
        rows = list(zip(df[tcol], df["Open"], df["High"], df["Low"], df["Close"], vol))
        return self._frame(rows).tail(count).reset_index(drop=True)


def get_provider(name: str = None) -> DataProvider:
    name = (name or config.DATA_PROVIDER).lower()
    table = {"twelvedata": TwelveDataProvider,
             "oanda": OandaProvider,
             "yfinance": YFinanceProvider}
    if name not in table:
        raise ValueError(f"Unknown DATA_PROVIDER '{name}'. Choose: {list(table)}")
    return table[name]()


_PROVIDER_CACHE = {}


def get_provider_for(asset_key: str) -> DataProvider:
    """Per-asset provider: honors an optional ASSETS[key]['provider'] override,
    else falls back to DATA_PROVIDER. Instances are cached so a mixed run
    (e.g. oil on yfinance, rest on Twelve Data) only builds each once."""
    name = (config.ASSETS[asset_key].get("provider") or config.DATA_PROVIDER).lower()
    if name not in _PROVIDER_CACHE:
        _PROVIDER_CACHE[name] = get_provider(name)
    return _PROVIDER_CACHE[name]
