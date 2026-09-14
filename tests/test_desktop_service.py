import json
from pathlib import Path
from unittest.mock import patch

import pytest

from patent2zemax import desktop_service as service
from patent2zemax.models import Prescription


def test_page_ranges():
    assert service.parse_pages('8-10, 12，9') == [8,9,10,12]
    assert service.parse_pages('') is None
    for bad in ['0','4-2','1-a','-1','1-10001','1;2','1.5']:
        with pytest.raises(ValueError): service.parse_pages(bad)


def test_save_atomic(tmp_path):
    p = Prescription(title='中文处方')
    dest = tmp_path/'nested'/'draft.json'
    service.save_prescription(p,dest)
    assert Prescription.model_validate_json(dest.read_text(encoding='utf-8')) == p
    assert list(dest.parent.iterdir()) == [dest]


def test_frozen_worker_command(monkeypatch):
    monkeypatch.setattr(service.sys,'frozen',True,raising=False)
    monkeypatch.setattr(service.sys,'executable','C:/软件/Patent2Zemax.exe')
    assert service.worker_command('export',Path('in.json'),Path('out.json')) == [
        'C:/软件/Patent2Zemax.exe','--worker','export','in.json','out.json']


def test_worker_failure_returns_structured_error(tmp_path):
    request,response = tmp_path/'in.json',tmp_path/'out.json'
    request.write_text('{}')
    assert service.worker_main('unsupported',request,response) == 1
    assert '未知' in json.loads(response.read_text(encoding='utf-8'))['error']


def test_worker_writes_export_result(tmp_path):
    request,response = tmp_path/'in.json',tmp_path/'out.json'
    request.write_text(json.dumps({'prescription':Prescription().model_dump(),'output':str(tmp_path/'lens')}))
    with patch('patent2zemax.zemax.export_prescription',return_value={'write_verified':True}):
        assert service.worker_main('export',request,response) == 0
    result=json.loads(response.read_text(encoding='utf-8'))
    assert result['write_verified'] is True
    assert result['output_directory'] == str(tmp_path/'lens')
