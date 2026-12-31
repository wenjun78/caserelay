"""Language switching preserves original evidence, versions, labels and keys."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desk
import localize
import learning
import relay_core
from test_sync import jira,settings
from test_jira_read import issue


class Language(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        desk.rehearsal(self.home,True)
        self.api=desk.Desk(self.home,True,True)
        self.config=dict(port=8080,model='demo-model')

    def test_returning_to_original_is_exact(self):
        before=self.api.call('state',dict(lang='en'))
        zh=self.api.call('state',dict(lang='zh'))
        self.assertEqual(self.api.call('state',dict(lang='en')),before)
        self.assertEqual(self.api.call('state',dict(lang='zh')),zh)
        for r in zh['tickets']:
            self.assertIn('ERP',r['title'])
            self.assertEqual(r['translation'],'translated')
            self.assertEqual(r['original']['labels'],r['labels'])
            self.assertEqual(r['original']['key'],r['key'])
        en=next(d for d in before['drafts'] if d['key']=='OPS-143')
        cn=next(d for d in zh['drafts'] if d['key']=='OPS-143')
        self.assertEqual(cn['text'],en['text'])
        self.assertIn('根因',cn['preview'])
        self.assertEqual(en['rev'],cn['rev'])
        self.assertEqual(zh['log'],before['log'])

    def test_original_chinese_and_unavailable_translation(self):
        src={'key':'OPS-7','title':'导入后组件成本缺失','summary':'该事项需要当地负责人判断。'}
        state=dict(tickets=[src],drafts=[],wiki=[])
        before=deepcopy(state)
        same=localize.render(state,'zh')['tickets'][0]
        self.assertEqual(same['translation'],'original')
        en=localize.render(state,'en')['tickets'][0]
        self.assertEqual(en['translation'],'mixed')
        self.assertEqual(en['title'],'Component cost missing after import')
        self.assertEqual(en['summary'],src['summary'])
        self.assertEqual(src,en['original'])
        self.assertEqual(state,before)

    def test_reject_remote_config(self):
        for bad in [{'url':'https://example.invalid'},dict(port=80,model='demo'),
                    dict(port=1024,model=''),dict(port=True,model='a')]:
            with self.assertRaises(ValueError):
                localize.validate(bad)

    @patch('localize.HTTPConnection')
    def test_optional_translation_transport_and_identifier_check(self,connection):
        response=connection.return_value.getresponse.return_value
        response.status=200
        def fake(entries):
            return json.dumps({'choices':[{'message':{'content':json.dumps(entries)}}]}).encode()
        parts=['Payment A-17 failed at 11:10.','ERP code C-018 missing.']
        response.read.return_value=fake(['A-17 在 11:10 支付失败。','缺少 ERP 编号 C-017。'])
        out=localize.model_translate(self.config,parts,'zh')
        self.assertEqual(out,{parts[0]:'A-17 在 11:10 支付失败。'})
        connection.assert_called_once_with('127.0.0.1',8080,timeout=10)
        self.assertEqual(connection.return_value.request.call_args.args[1],'/v1/chat/completions')
        for bad in (fake(['一个']),b'bad format',fake(['',''])):
            response.read.return_value=bad
            self.assertEqual(localize.model_translate(self.config,parts,'zh'),{})
        response.status=302
        self.assertFalse(localize.model_translate(self.config,parts,'zh'))

    @patch('localize.HTTPConnection')
    def test_no_implicit_translation_and_no_same_language_calls(self,connection):
        state=self.api.call('state',{})
        localize.render(state,'zh')
        localize.render(state,'en',cfg=self.config)
        connection.assert_not_called()

    @patch('localize.model_translate')
    def test_only_selected_excerpts_and_no_feedback_sent(self,model):
        model.return_value={'Outage at noon':'中午发生故障'}
        state=dict(tickets=[dict(key='OPS-3',title='Outage at noon',summary='A payment failed'),
                            dict(key='OPS-4',title='Separate incident',summary='Different issue')],
                   drafts=[dict(key='OPS-4',text='Unrelated proposal',messages=[dict(text='Keep private')])],wiki=[])
        result=localize.render(state,'zh','OPS-3',self.config)
        self.assertEqual(result['tickets'][0]['title'],'中午发生故障')
        self.assertEqual(model.call_args.args[1],['Outage at noon','A payment failed'])
        self.assertEqual(result['tickets'][1]['translation'],'unavailable')

    def test_chat_shows_dated_resolution_and_contact_evidence(self):
        ask=lambda text,lang='en':self.api.call('ask',dict(key='OPS-143',text=text,lang=lang))['answer']
        self.assertIn('2026-06-20T12:10',ask('Show comments'))
        self.assertIn('根因：该成本',ask('根因与处理方法','zh'))
        self.assertIn('Yuna Lim',ask('Who is the pricer?'))
        self.assertNotIn('Anika Rao',ask('Who is the pricer?'))
        self.assertIn('Anika Rao',ask('List all pricers'))
        self.assertEqual(len(desk.bridge(self.home,'','pricers')),2)

    def test_original_chinese_evidence_survives_normalization(self):
        cfg=settings()
        cfg['jira']['include_comments']=True
        with tempfile.TemporaryDirectory() as tmp:
            row=issue(description='范围：MY ERP',comment={'comments':[{'body':'根因：成本已计入上级部件。'}]})
            relay_core.sync(cfg,Path(tmp),jira(row))
            current=learning.dispatch(Path(tmp),'support',False)
            raw=current['tickets'][0]['evidence'][-1]
            self.assertIn('根因：',raw['original'])
            self.assertIn('Root cause:',raw['text'])
