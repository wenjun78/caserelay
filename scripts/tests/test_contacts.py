import unittest
from contacts import contacts


class NamedRoles(unittest.TestCase):
    def test_explicit_contact(self):
        note = "\nERP cost owner for MY: Mei Lin"
        self.assertEqual(contacts(note),[dict(name="Mei Lin",role="cost",system="ERP",scope="MY",
                                             basis="explicit",line=2,evidence=note.strip())])

    def test_scope(self):
        for line,name,role,system,scope,basis in [
            ("MY ERP cost owner: Mei Lin", "Mei Lin","cost","ERP","MY","explicit"),
            ("CRM pricer: Alex Tan","Alex Tan","price","CRM","","explicit"),
            ("Please contact Mei Lin for ERP cost in MY.","Mei Lin","cost","ERP","MY","referral"),
            ("CRM 系统负责人：王伟","王伟","system","CRM","","explicit"),
            ("请联系张三处理 ERP 成本","张三","cost","ERP","","referral"),
            ("王伟负责亚太区 OMS 定价。","王伟","price","OMS","亚太区","explicit"),
            ("Mei Lin is no longer the CRM owner.","Mei Lin","system","CRM","","former"),
        ]:
            with self.subTest(line=line):
                hit,=contacts(line)
                self.assertEqual((hit["name"],hit["role"],hit["system"],hit["scope"],hit["basis"]),
                                 (name,role,system,scope,basis))

    def test_ignore_uncertain_attribution(self):
        for line in ("Can Mei Lin handle ERP pricing?", "I will update the cost in ERP.",
                     "Maybe Alex is the ERP owner.", "Mei Lin might be the cost owner.",
                     "ERP owner: Finance Team", "ERP cost owner: TBD",
                     "Alex Tan owns cost and price in ERP.", "> Mei Lin is the CRM owner.",
                     "Regards,\nERP Cost Owner: Mei Lin", "Alex Tan owns ERP and CRM cost.",
                     "张三不负责 ERP 成本", "张三并非负责 ERP 成本", "谁负责 ERP 成本？",
                     "我可能负责 ERP 成本","CRM 系统负责人：暂未确定","请帮忙更新 ERP 成本"):
            with self.subTest(line=line):self.assertEqual(contacts(line),[])

    def test_no_identity_guess(self):
        for line in ["I am the ERP cost owner.", "我是ERP成本负责人", "ERP owner: anonymous@example.test",
                     "ERP owner: Mei Lin <ml@example.test>", "ERP cost owner: @unverified"]:
            self.assertEqual(contacts(line),[])


if __name__=="__main__":unittest.main()
