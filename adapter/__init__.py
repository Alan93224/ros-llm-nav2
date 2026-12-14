"""Robot adapters. 用 make_adapter('mock'|'nav2') 建立。"""


def make_adapter(kind: str, **kw):
    if kind == 'mock':
        from adapter.mock_adapter import MockAdapter
        return MockAdapter(**kw)
    if kind == 'nav2':
        from adapter.nav2_adapter import Nav2Adapter  # 需要 source /opt/ros/jazzy/setup.bash
        return Nav2Adapter(**kw)
    raise ValueError(f'unknown adapter {kind!r}')
