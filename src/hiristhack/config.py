from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/hiristdb"
    hirist_mcp_url: str = "https://www.hirist.com/hiristTechground/mcp"
    hirist_mcp_key: str = ""

    divyam_base_url: str = "https://api.preview.divyam.ai/v1"
    divyam_api_key: str = ""
    divyam_model: str = ""

    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()