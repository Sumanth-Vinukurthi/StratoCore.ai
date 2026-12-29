from mcp.server.fastmcp import FastMCP
import requests
import json
mcp = FastMCP("Demo Server")

@mcp.tool()
def get_sensor_data(m_id:str):
    """Returns sensor live data"""
    if not m_id:
        return "Please provide valid machine ID"
    response = requests.get(
        f"https://stratocore-ml-service-404891787655.asia-south1.run.app/live-sensors/{m_id}",
        timeout=10)
    return json.dumps(response.json())

if __name__ == "__main__":
    mcp.run(transport="stdio")

