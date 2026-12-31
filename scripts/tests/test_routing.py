"""Read-only, fictional Jira histories for routing and duplicate review."""
import json
import unittest
from unittest.mock import Mock

import jira_read
import relay_core
import routing
from test_jira_read import config, issue

CLOSED = {'statusCategory': {'key': 'done'}}
OPEN = {'statusCategory': {'key': 'new'}}
TITLE = 'MY ERP cost missing after import'
BRIEF = 'A component cost is missing on the MY quote after import.'
TARGET = issue('OPS-500', summary=TITLE, description=BRIEF)


def closed(n, name='Ada Tan', account='anon-a', seconds=7200, **extra):
    data = dict(summary=TITLE, description=BRIEF+'\nResolution: Confirmed release.',
                created='2026-11-20T01:00:00Z', resolutiondate='2026-11-20T09:00:00Z',
                updated='2026-11-21T01:00:00Z', status=CLOSED, timespent=seconds,
                assignee={'displayName':name, 'accountId':account,
                          'emailAddress':'hidden@example.invalid', 'name':'private-login'})
    return issue(f'OPS-{n}',**dict(data, **extra))


def snapshot(items, **settings):
    cfg = config(**settings)
    data = ({'total':len(items),'startAt':0} if cfg['kind']=='datacenter' else {'isLast':True})
    get = Mock(return_value=dict(data, issues=items))
    rows = list(jira_read.snapshot(cfg, get))
    packets = [routing.enrich(relay_core.summarize(r), r) for r in rows]
    routing.decorate(packets)
    return {p['record']['source']:p['focus'] for p in packets}, get.call_args.args[1]['fields']


def handlers(*issues):
    return snapshot([TARGET,*issues])[0]['OPS-500']['handlers']


class RoutingTests(unittest.TestCase):
    def test_source_fields_and_no_customer_identity(self):
        result, fields = snapshot([closed(1), TARGET])
        self.assertTrue({'timespent','resolutiondate','assignee'} <= set(fields.split(',')))
        self.assertTrue({'worklog','reporter','creator','comment'}.isdisjoint(fields.split(',')))
        self.assertEqual(result['OPS-1']['work_hours'],2)
        self.assertEqual(result['OPS-1']['elapsed_hours'],8)
        self.assertEqual(result['OPS-1']['handler'],'Ada Tan')
        self.assertNotIn('handler',result['OPS-500'])
        for private in ['hidden@example.invalid', 'anon-a', 'private-login', 'identity', 'accountId']:
            self.assertNotIn(private,json.dumps(result))

    def test_opt_out(self):
        visible, fields = snapshot([closed(1),TARGET], include_routing=False)
        self.assertTrue({'assignee','timespent','resolutiondate'}.isdisjoint(fields.split(',')))
        self.assertNotIn('handlers',visible['OPS-500'])
        self.assertFalse({'handler','work_hours','elapsed_hours'} & visible['OPS-1'].keys())
        self.assertNotIn('Ada Tan',str(visible))
        for bad in ['true',1,None,[]]:
            with self.assertRaises(ValueError):
                snapshot([], include_routing=bad)

    def test_administrative_closes_do_not_teach(self):
        for enabled in (True, False):
            for fields in (dict(resolution={'name':'Duplicate'}),
                           dict(status=dict(CLOSED, name='Cancelled')),
                           dict(resolution={'name':'重复问题'})):
                row=jira_read._record(closed(1, **fields), config(include_routing=enabled))
                self.assertTrue(row['excluded_resolution'])
                self.assertEqual('routing' in row, enabled)
        self.assertNotIn('excluded_resolution', jira_read._record(closed(1,resolution={'name':'Fixed'}), config()))

    def test_chinese_english_overlap(self):
        target=issue('OPS-404',summary='ERP 组件成本缺失',description='马来西亚 报价导入后缺失组件成本。')
        result,_=snapshot([closed(1),target])
        self.assertEqual(result['OPS-404']['handlers'][0]['keys'],['OPS-1'])

    def test_count_uses_all_relevant_resolutions(self):
        items = [closed(i,seconds=3600*i) for i in range(1,9)]
        items += [closed(10,'Lin Mei','anon-b',3600),closed(11,'Chris Grey','anon-c',1800)]
        result = handlers(*items)
        self.assertEqual([r['name'] for r in result],['Ada Tan','Chris Grey','Lin Mei'])
        self.assertEqual([r['count'] for r in result],[8,1,1])
        self.assertEqual(result[0]['timed'],8)
        self.assertEqual(result[0]['median_hours'],4.5)
        self.assertEqual(len(result[0]['keys']),5)
        self.assertEqual(handlers(*reversed(items)),result)

    def test_elapsed_time_and_worklog_are_never_combined(self):
        result, = handlers(closed(1,seconds=None), closed(2,seconds=3600), closed(3,seconds=0))
        self.assertEqual((result['count'], result['metric'],result['timed'],result['median_hours']),
                         (3,'worklog',1,1))
        elapsed, = handlers(closed(4,seconds=False),
                            closed(5,seconds=-2,resolutiondate='2026-11-20T19:00:00+0800'))
        self.assertEqual((elapsed['metric'],elapsed['timed'],elapsed['median_hours']),('elapsed',2,9))
        unknown, = handlers(closed(6,seconds=None,resolutiondate=None))
        self.assertEqual((unknown['metric'],unknown['timed'],unknown['median_hours']),('unknown',0,None))

    def test_resolved_before_target_and_reopened(self):
        self.assertEqual(handlers(
            closed(1,status=OPEN,resolution={'name':'Fixed'}),
            closed(2,updated='2026-12-09T00:00:00Z',resolutiondate='2026-12-08T10:00:00Z'),
            closed(3,updated='2026-12-09T00:00:00Z',resolutiondate=None),
            closed(4, resolutiondate='2026-11-20T00:00:00Z'),
            closed(5,resolution={'name':'Duplicate'}),
            closed(6,resolutiondate='invalid')),[])
        older, = handlers(closed(1,updated='2026-12-09T00:00:00Z'))
        self.assertEqual(older['count'],1)

    def test_display_name_collisions_and_invalid_assignees(self):
        self.assertEqual(handlers(closed(1),closed(2,account='other')),[])
        for person in (None,{}, {'name':'login','displayName':'login'}, {'displayName':'No Identifier'},
                       {'accountId':'a','displayName':'A Person','active':False},
                       {'accountId':'b','displayName':'A Person','accountType':'app'},
                       {'accountId':'c','displayName':'person@example.invalid'},
                       {'accountId':'d','displayName':'Automation Bot'}):
            self.assertEqual(handlers(closed(1,assignee=person)),[])
        dc=closed(2,assignee={'key':'hidden-dc-key','displayName':'林梅'})
        view, _ = snapshot([TARGET,dc],kind='datacenter')
        self.assertEqual(view['OPS-500']['handlers'][0]['name'],'林梅')
        self.assertNotIn('hidden-dc-key',str(view))

    def test_incompatible_scopes_or_weak_evidence(self):
        x=closed(1)
        x['key']='OPS2-1'
        x['fields']['project']['key']='OPS2'
        self.assertEqual(handlers(
            x, closed(2,summary='SG ERP cost missing after import',description='SG missing component cost after import'),
            closed(3,summary='MY CRM cost missing after import',description=BRIEF),
            closed(4,summary='MY ERP negative cost after import',description='Negative cost after import.'),
            closed(5,summary='Warehouse access denied',description='Server rejected the login.')),[])
        none,_=snapshot([issue('OPS-6',summary='Please help',description=None),
                         issue('OPS-7',summary='Please help',description=None)])
        self.assertEqual(none['OPS-6']['duplicates'],[])

    def test_other_subjects_need_no_built_in_vocabulary(self):
        title='Finance user cannot open the month-end report'
        brief='The user gets access denied when opening the month-end report in BI.'
        target=issue('OPS-500',summary=title,description=brief+' User U-7712.')
        same=issue('OPS-501',summary=title,description=brief+' User U-7712.')
        other_user=issue('OPS-502',summary=title,description=brief+' User U-9001.')
        other_text=issue('OPS-503',summary=title,description='The report opens and shows last month.')
        done=[closed(n,summary=title,description=brief+'\nResolution: Restored the report role.') for n in (1,2)]
        unrelated=closed(3,'Lin Mei','anon-b',summary='Label printer prints blank pages',
                         description='The dock printer prints blank labels.')
        other_market=closed(4,'Chris Grey','anon-c',summary='SG '+title,description='SG. '+brief)
        view,_=snapshot([target,same,other_user,other_text,*done,unrelated])
        self.assertEqual([d['key'] for d in view['OPS-500']['duplicates']],['OPS-501'])
        self.assertEqual([(h['name'],h['count'],h['keys']) for h in view['OPS-500']['handlers']],
                         [('Ada Tan',2,['OPS-2','OPS-1'])])
        # The same headline alone is still not a duplicate, in any subject.
        bare,_=snapshot([issue('OPS-6',summary=title,description=None),issue('OPS-7',summary=title,description=None)])
        self.assertEqual(bare['OPS-6']['duplicates'],[])
        # A resolution recorded for another market does not suggest an assignee for this one.
        my,_=snapshot([issue('OPS-500',summary='MY '+title,description='MY. '+brief),other_market,*done])
        self.assertEqual([h['name'] for h in my['OPS-500']['handlers']],['Ada Tan'])

    def test_possible_duplicates_are_references_only(self):
        same=issue('OPS-501',summary=TITLE,description=BRIEF)
        unrelated=issue('OPS-502',summary=TITLE,description='Missing cost in a different batch')
        result,_=snapshot([TARGET, same, unrelated, closed(3)])
        flagged=result['OPS-500']['duplicates']
        self.assertEqual([m['key'] for m in flagged],['OPS-501','OPS-3'])
        self.assertEqual([m['status'] for m in flagged],['open','resolved'])
        self.assertTrue(all(m['reason'] for m in flagged))
        self.assertNotIn('OPS-500',str(flagged))
        self.assertEqual(result['OPS-500']['basis'],'open')

    def test_same_product_different_org_environment_or_item(self):
        def entry(n, details):
            return issue(f'OPS-{n}', summary=TITLE, description=details)
        data=[entry(1,'Missing cost for SKU A111 in MY10 PROD.'),
              entry(2,'Missing cost for SKU A111 in MY20 PROD.'),
              entry(3,'Missing cost for SKU A111 in MY10 UAT.'),
              entry(4,'Missing cost for SKU A112 in MY10 PROD.'),
              entry(5,'Also missing cost for SKU A111 in MY10 PROD.')]
        result,_=snapshot(data)
        self.assertEqual([d['key'] for d in result['OPS-1']['duplicates']],['OPS-5'])


if __name__ == '__main__':
    unittest.main()
