from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field


def _to_utc(dt: datetime) -> datetime:
    # SQLite returns naive datetimes; they are always stored as UTC.
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


UTCDatetime = Annotated[datetime, AfterValidator(_to_utc)]


# ---------- Auth ----------
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class GoogleLoginIn(BaseModel):
    credential: str = Field(min_length=20, max_length=8192)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: EmailStr
    role: str = "VIEWER"
    google_email_verified: bool = False
    created_at: UTCDatetime | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ---------- Sensors ----------
class ReadingIn(BaseModel):
    """Payload sent by the ESP32 / sensor node."""
    ph: float = Field(ge=0, le=14)
    turbidity: float = Field(ge=0)
    tds: float = Field(ge=0)
    temperature: float
    mq136: float = Field(ge=0)
    dissolved_oxygen: float | None = Field(default=None, ge=0)
    battery_voltage: float | None = Field(default=None, ge=0)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class SensorCardOut(BaseModel):
    """Matches the shape of src/data/mockSensorData.js"""
    name: str
    value: float
    unit: str
    status: Literal["Normal", "Watch", "Alert"]


class LatestSensorsOut(BaseModel):
    timestamp: UTCDatetime
    overall_status: str
    score: int
    sensors: list[SensorCardOut]
    is_demo: bool = False


class HistoryPoint(BaseModel):
    """Matches the historyData shape in History.jsx"""
    id: int
    device_id: str
    time: str
    timestamp: UTCDatetime
    ph: float
    turbidity: float
    tds: float
    temperature: float
    mq136: float
    is_demo: bool = False


class ReadingPatch(BaseModel):
    ph: float | None = Field(default=None, ge=0, le=14)
    turbidity: float | None = Field(default=None, ge=0)
    tds: float | None = Field(default=None, ge=0)
    temperature: float | None = None
    mq136: float | None = Field(default=None, ge=0)
    dissolved_oxygen: float | None = Field(default=None, ge=0)
    battery_voltage: float | None = Field(default=None, ge=0)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    timestamp: UTCDatetime | None = None

    model_config = ConfigDict(extra="forbid")


# ---------- Analysis ----------
class AnalysisOut(BaseModel):
    status: str
    confidence: int
    issue: str
    solution: str
    is_demo: bool = False


# ---------- Location / camera ----------
class LocationOut(BaseModel):
    latitude: float | None
    longitude: float | None
    label: str = "Latest Reading"
    timestamp: UTCDatetime | None
    is_demo: bool = False


class CameraLatestOut(BaseModel):
    online: bool
    image_url: str | None
    captured_at: UTCDatetime | None
    is_demo: bool = False


# ---------- Settings ----------
class SettingsIO(BaseModel):
    alertThreshold: Literal["Low", "Medium", "High"] = "Medium"
    samplingRate: int = Field(default=5, ge=1, le=60)
    emailNotifications: bool = True
    cameraStreamQuality: str = "Medium (720p)"
    apiEndpoint: str = "http://localhost:8000/api"
