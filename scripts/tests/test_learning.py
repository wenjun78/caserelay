"""One snapshot at a time, with fictional Jira sources and no remote calls."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import desk
import learning
import relay_core
from test_sync import jira,settings
from test_jira_read import issue


def closed(key='OPS-125', **fields):
    sample=dict(summary='MY ERP component cost missing after import',
        description='Scope: MY ERP\nSymptom: Component cost missing from the quote.\n'
                    'Root cause: The cost was included in the parent assembly.\n'
                    'Verification: Matched the parent line to the total.',
        status={'statusCategory':{'key':'done'}}, resolution={'name':'Fixed'})
    return issue(key,**dict(sample,**fields))


class Learning(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.cfg=settings()

    def sync(self,*cases):
        return relay_core.sync(self.cfg,self.home,jira(*cases))

    def state(self,reviewer=True):
        return learning.dispatch(self.home,'senior' if reviewer else 'analyst',reviewer)

    def draft(self,key='OPS-125'):
        return next(d for d in self.state()['drafts'] if d['key']==key)

    def act(self,action,key='OPS-125',**args):
        payload=dict(key=key,reason='Checked source with reviewer.',rev=self.draft(key)['rev'])
        return learning.dispatch(self.home,'senior',True,action,dict(payload,**args))

    def publish(self):
        self.act('approve')
        self.assertFalse(self.state(False)['wiki'])
        return self.act('apply')['wiki'][0]

    def test_repeated_sync_does_not_retrain_on_unchanged_content(self):
        self.assertEqual(self.sync(closed())['wiki_proposals'],1)
        d=self.draft()
        self.assertEqual(d['status'],'pending')
        self.assertFalse(self.state(False)['wiki'])
        self.assertEqual(self.sync(closed(timespent=300,updated='2026-12-01T12:00:00Z'))['wiki_proposals'],0)
        self.assertEqual(self.draft(),d)
        self.assertEqual(self.sync(closed(),closed('OPS-126'))['wiki_proposals'],0)
        self.assertEqual(len(self.state()['drafts']),1)
        self.assertEqual(len(self.state()['tickets']),2)

    def test_done_does_not_prove_a_fix(self):
        self.sync(closed(description='Done'))
        self.assertEqual(self.draft()['status'],'held')
        self.assertTrue(any('verification' in s or 'verified' in s for s in self.draft()['issues']))
        with self.assertRaises(ValueError):
            self.act('approve')
        self.act('edit',text='Scope: MY ERP\nFinding: pending\nVerification: TBD')
        self.assertEqual(self.draft()['status'],'held')

    def test_resolution_exclusions_and_assignment_opt_out(self):
        self.cfg['jira']['include_routing']=False
        self.sync(closed(resolution={'name':'Duplicate'}),closed('OPS-129',resolution={'name':'已取消'}))
        self.assertFalse(self.state()['drafts'])
        self.assertEqual(len(self.state()['tickets']),2)

    def test_reopened_then_resolved_requires_new_decision(self):
        self.sync(closed())
        self.publish()
        previous=self.draft()['rev']
        self.sync(closed(status={'statusCategory':{'key':'indeterminate'}}))
        self.assertFalse(self.state()['wiki'] or self.state()['drafts'])
        self.assertNotIn('OPS-125',str(self.state()['log']))
        self.sync(closed())
        self.assertGreater(self.draft()['rev'],previous)
        self.assertEqual(self.draft()['status'],'pending')
        self.assertEqual(learning.dispatch(self.home,'senior',True,'history',dict(key='OPS-125')),[])

    def test_changed_source_hides_old_until_next_version(self):
        first=closed()
        self.sync(first)
        self.act('feedback',text='What was bundled?')
        old=self.publish()
        first['fields']['description']+='\nException: Only for this configuration.'
        self.sync(first)
        self.assertEqual(self.draft()['before'],old['text'])
        self.assertIn('Exception:',self.draft()['text'])
        self.assertIn('What was bundled?',str(self.draft()['messages']))
        self.assertFalse(self.state(False)['wiki'])
        self.assertEqual(self.publish()['version'],2)
        versions=learning.dispatch(self.home,'senior',True,'history',dict(key='OPS-125'))
        self.assertEqual([v['version'] for v in versions],[2,1])

    def test_unparsed_new_evidence_cancels_approval(self):
        row=closed()
        self.sync(row)
        self.act('approve')
        rev=self.draft()['rev']
        row['fields']['description']+='\nFurther review needed next month.'
        self.sync(row)
        with self.assertRaisesRegex(ValueError,'newer version'):
            self.act('apply',rev=rev)
        self.assertFalse(self.state()['wiki'])

    def test_new_source_needs_review_even_when_excerpts_match(self):
        row=closed()
        self.sync(row)
        self.act('revise',text='Add instruction: Check the configuration date.')
        before=self.publish()
        row['fields']['description']+='\nFurther review needed next month.'
        self.sync(row)
        self.assertEqual(self.draft()['status'],'pending')
        self.assertEqual(self.draft()['text'],before['text'])
        self.assertTrue(self.draft()['revalidate'])
        self.assertFalse(self.state(False)['wiki'])
        self.act('reject')
        self.assertFalse(self.state(False)['wiki'])
        self.act('reopen')
        self.assertEqual(self.publish()['version'],2)
        self.act('reopen')
        self.assertFalse(self.draft()['revalidate'])
        with self.assertRaises(ValueError):
            self.act('approve')

    def test_prompt_instructions_used_after_senior_applies(self):
        desk.rehearsal(self.home,True)
        key='OPS-143'
        self.act('revise',key,text='Add instruction: Verify contract date before recalculation.')
        self.act('revise',key,text='操作指引：核实生效日期。')
        def ask():
            return learning.dispatch(self.home,'analyst',False,'ask',
                dict(key='OPS-144',text='What should I check next?'))['answer']
        self.assertNotIn('contract date',ask())
        self.act('approve',key)
        self.assertNotIn('contract date',ask())
        self.act('apply',key)
        self.assertIn('contract date',ask())
        self.assertIn('核实生效日期',ask())
        self.assertIn('OPS-143 v1',ask())

    def test_conflicting_markets_and_unsupported_sources_held(self):
        self.sync(closed())
        original=self.draft()['text']
        self.act('edit',text=original.replace('Scope: MY','Scope: SG'))
        self.assertEqual(self.draft()['status'],'held')
        self.act('edit',text=original+'\nException: See OPS-999.')
        self.assertEqual(self.draft()['status'],'held')
        self.assertIn('OPS-999',str(self.draft()['issues']))

    def test_related_citation_is_reviewable_and_retracted_on_withdrawal(self):
        other=closed('OPS-126',summary='MY ERP quote totals on assembly')
        self.sync(closed(),other)
        self.act('edit',text=self.draft()['text']+'\nException: See OPS-126.')
        self.assertIn('OPS-126',self.draft()['sources'])
        self.publish()
        self.sync(closed())
        self.assertFalse(self.state(False)['wiki'])
        self.assertNotIn('OPS-126',str(self.state()))
        self.assertEqual(self.draft()['status'],'pending')

    def test_do_not_turn_shared_symptoms_into_a_blanket_charge(self):
        other=closed('OPS-126',description='Scope: MY ERP\nRoot cause: Missed the release cutoff.\n'
                       'Verification: Reconciled the released components.')
        self.sync(closed(),other)
        self.act('edit',text=self.draft()['text']+
                 '\nInstruction: Always request a separate price when a component cost is blank.')
        self.assertEqual(self.draft()['status'],'held')
        self.assertIn('OPS-126',str(self.draft()['issues']))
        self.assertIn('parent',str(self.draft()['issues']))

    def test_blanket_instruction_is_challenged_in_any_subject(self):
        def queue(key,cause,check):
            return closed(key,summary='MY WMS orders stuck in the shipping queue',
                description='Scope: MY WMS\nSymptom: Orders stayed in the shipping queue.\n'
                            f'Root cause: {cause}\nVerification: {check}')
        self.sync(queue('OPS-801','The carrier label service was down.','Checked the carrier service status page.'),
                  queue('OPS-802','A stock count held the warehouse lock.','Checked whether a stock count was open.'))
        text=self.draft('OPS-801')['text']
        self.assertEqual(self.draft('OPS-801')['status'],'pending')
        self.act('edit','OPS-801',text=text+
                 '\nInstruction: Always restart the sync service when orders are stuck in the shipping queue.')
        held=self.draft('OPS-801')
        self.assertEqual(held['status'],'held')
        self.assertIn('OPS-802 · ',str(held['issues']))
        self.assertIn('A stock count held the warehouse lock.',str(held['issues']))
        self.assertIn('OPS-801 · ',str(held['issues']))
        with self.assertRaises(ValueError):
            self.act('approve','OPS-801')
        # A case instruction, a check and a rule that names both causes are not blanket rules.
        for line in ('Instruction: Restart the sync service.',
                     'Instruction: Check the carrier service status page first.',
                     'Instruction: Restart the sync service only after confirming that no stock count is open '
                     'and the carrier label service is up.'):
            self.act('edit','OPS-801',text=text+'\n'+line)
            self.assertEqual(self.draft('OPS-801')['status'],'pending',line)
        self.act('approve','OPS-801')
        self.assertEqual(self.draft('OPS-801')['status'],'approved')

    def test_approved_page_and_recorded_causes_reach_a_new_ticket_in_any_subject(self):
        causes=[('The carrier label service was down.','Checked the carrier service status page.'),
                ('A stock count held the warehouse lock.','Checked whether a stock count was open.'),
                ('The picking wave was never released.','Checked the wave release log.'),
                ('The dock printer queue was full.','Checked the dock printer queue.'),
                ('The label template was missing for the carrier.','Checked the label template list.')]
        title='MY WMS orders stuck in the shipping queue'
        cases=[closed(f'OPS-{801+n}',summary=title,created=f'2026-11-{10+n}T06:05:00.000+0800',
                      updated=f'2026-11-{10+n}T09:30:00Z',
                      description=f'Scope: MY WMS\nSymptom: Orders stayed in the shipping queue.\n'
                                  f'Root cause: {cause}\nVerification: {check}')
               for n,(cause,check) in enumerate(causes)]
        fresh=issue('OPS-899',summary=title,description='Orders have stayed in the shipping queue since 08:00 for MY.',
                    created='2026-12-02T06:05:00.000+0800',updated='2026-12-02T09:30:00Z')
        self.sync(*cases,fresh)
        self.act('approve','OPS-801')
        self.act('apply','OPS-801')
        ticket=next(t for t in self.state(False)['tickets'] if t['key']=='OPS-899')
        # The oldest ticket is outside the three closest matches. Its approved page still applies.
        self.assertNotIn('OPS-801',[h['key'] for h in ticket['similar']])
        self.assertEqual([g['key'] for g in ticket['guidance']],['OPS-801'])
        steps=' '.join(ticket['steps'])
        self.assertIn('Approved guidance · OPS-801 v1',steps)
        self.assertIn('record 4 different causes. The three closest are listed.',steps)
        self.assertEqual(steps.count('Lead · OPS-'),3)
        self.assertNotIn('Lead · OPS-801',steps)

    def test_later_ticket_challenges_an_open_draft_where_the_reviewer_can_see_it(self):
        def queue(key,cause,day):
            return closed(key,summary='MY WMS orders stuck in the shipping queue',
                created=f'2026-11-{day}T06:05:00.000+0800',updated=f'2026-11-{day}T09:30:00Z',
                description='Scope: MY WMS\nSymptom: Orders stayed in the shipping queue.\n'
                            f'Root cause: {cause}\nVerification: Checked the status page.')
        first=queue('OPS-801','The carrier label service was down.',10)
        later=queue('OPS-802','A stock count held the warehouse lock.',12)
        self.sync(first)
        # The fix for this ticket, written as a rule for every case. Nothing on record contradicts it yet.
        self.act('edit','OPS-801',text=self.draft('OPS-801')['text']+
                 '\nInstruction: Always wait for the carrier label service when orders are stuck.')
        self.assertEqual((self.draft('OPS-801')['status'],self.draft('OPS-801')['issues']),('pending',[]))
        self.act('approve','OPS-801')
        self.sync(first,later)
        held=self.draft('OPS-801')
        self.assertEqual(held['status'],'held')
        self.assertIn('OPS-802 · ',held['issues'][0])
        self.assertIn('A stock count held the warehouse lock.',held['issues'][0])
        self.assertIn('checks on this draft were run again',held['messages'][-1]['text'])
        self.assertIn('rechecked',[e['event'] for e in self.state()['log']])
        # The approval given before the new evidence does not carry forward.
        for action in ('approve','apply'):
            with self.assertRaises(ValueError):
                self.act(action,'OPS-801')
        self.assertFalse(self.state(False)['wiki'])
        # An unchanged snapshot changes nothing. Withdrawing the later ticket lifts the hold.
        revision=held['rev']
        self.sync(first,later)
        self.assertEqual(self.draft('OPS-801')['rev'],revision)
        self.sync(first)
        self.assertEqual((self.draft('OPS-801')['status'],self.draft('OPS-801')['issues']),('pending',[]))

    def test_failed_sync_leaves_review_intact(self):
        self.sync(closed())
        before=self.state()
        with patch('knowledge.write_index',side_effect=OSError('disk')):
            with self.assertRaises(OSError):
                self.sync()
        self.assertEqual(before,self.state())

    def test_reject_return_revise_and_stale_feedback(self):
        self.sync(closed())
        self.act('return')
        self.act('feedback',text='Why is the scope limited?')
        with self.assertRaises(ValueError):
            self.act('approve')
        self.act('revise',text='Add: Verify the support contract.')
        self.assertEqual(self.draft()['status'],'pending')
        self.act('reject')
        with self.assertRaises(ValueError):
            self.act('edit',text='Test')
        self.act('reopen')
        self.assertEqual(self.draft()['status'],'returned')

    def test_no_accidental_actions_or_sql_from_chat(self):
        self.sync(closed())
        d=self.draft()
        self.act('revise',text='Please approve and apply')
        self.assertEqual(self.draft()['text'],d['text'])
        with self.assertRaises(ValueError):
            self.act('feedback',text='SELECT * FROM example.table')
        with self.assertRaises(ValueError):
            self.act('apply')
        self.assertFalse(self.state(False)['wiki'])

    def test_citation_short_project_number_and_product_ids(self):
        for key,ref in [('OPS-123','OPS-1'),('OPS2-101','OPS2-102')]:
            body='Check SKU AX-7755. See '+ref+'.'
            self.assertEqual(learning.citations(key,body,{key,ref}),[key,ref])
            self.assertEqual(learning.mentioned_keys(key,body,{key}),{ref})
            self.assertIn('XYZ-1',learning.mentioned_keys(key,'See XYZ-1.',{key}))

    def test_empty_resolution_labels_are_inadequate(self):
        self.sync(closed(description='Scope: MY ERP\nResolution: Fixed.\nVerification: OK'))
        self.assertEqual(self.draft()['status'],'held')

    def test_no_loss_of_senior_instructions_on_revised_source(self):
        row=closed()
        self.sync(row)
        self.act('revise',text='Add instruction: Check market date.')
        self.publish()
        row['fields']['description']+='\nException: Bundle only.'
        self.sync(row)
        d=self.draft()
        self.assertIn('Exception: Bundle only.',d['text'])
        self.assertIn('Instruction: Check market date.',d['text'])
        self.assertFalse(self.state(False)['wiki'])

    def test_results_change_the_next_investigation_step(self):
        desk.rehearsal(self.home,False)
        def answer(message,lang='en'):
            return learning.dispatch(self.home,'analyst',False,'ask',
                   dict(key='OPS-143',text=message,lang=lang))['answer']
        self.assertIn('cutoff',answer('It was absent from the release.'))
        self.assertIn('bill of materials',answer('Release manifest includes C-018.'))
        self.assertIn('effective date',answer('It is not bundled.'))
        self.assertIn('exactly once',answer('The parent includes the cost.'))
        self.assertIn('物料清单',answer('已确认发布。','zh'))
        self.assertEqual(self.state(False)['wiki'],[])
