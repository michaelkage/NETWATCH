from netwatch.core.application import MonitoringService
from netwatch.core.engine import MonitorTarget


def test_service_target_lifecycle_and_history(tmp_path):
    received = []
    service = MonitoringService(tmp_path / "service.sqlite3", on_result=received.append)
    target = MonitorTarget.create("localhost", interval=0.2, timeout=0.5)
    service.add_target(target)
    assert service.targets()[0].target_id == target.target_id
    service.pause_target(target.target_id)
    assert not service.targets()[0].enabled
    service.resume_target(target.target_id)
    service.remove_target(target.target_id)
    assert service.targets() == ()
    service.close()
