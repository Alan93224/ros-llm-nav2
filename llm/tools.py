"""給 Ollama /api/chat 的 tool 定義（OpenAI function 格式）。對應 adapter/base.py 的介面。"""

TOOLS = [
    {'type': 'function', 'function': {
        'name': 'navigate_to',
        'description': '讓機器人導航到一個已知地點。location 必須是 list_locations 回傳的地點名稱（或其別名）。',
        'parameters': {'type': 'object', 'properties': {
            'location': {'type': 'string', 'description': '地點名稱，例如「廚房」'}},
            'required': ['location']}}},
    {'type': 'function', 'function': {
        'name': 'spin',
        'description': '讓機器人原地旋轉。正值逆時針（左轉），負值順時針（右轉）。轉一圈 = 360。範圍 -720 到 720，不可為 0。',
        'parameters': {'type': 'object', 'properties': {
            'degrees': {'type': 'number', 'description': '旋轉角度（度）'}},
            'required': ['degrees']}}},
    {'type': 'function', 'function': {
        'name': 'get_pose',
        'description': '查詢機器人目前的位置、朝向，以及最近的地點。',
        'parameters': {'type': 'object', 'properties': {}}}},
    {'type': 'function', 'function': {
        'name': 'list_locations',
        'description': '列出所有可以導航的地點名稱與別名。',
        'parameters': {'type': 'object', 'properties': {}}}},
    {'type': 'function', 'function': {
        'name': 'stop',
        'description': '立即停止機器人，取消目前任務。',
        'parameters': {'type': 'object', 'properties': {}}}},
]
