# --------------------------------------------------------------------------------------------
# Copyright (c) Microsoft Corporation. All rights reserved.
# Licensed under the MIT License. See License.txt in the project root for license information.
# --------------------------------------------------------------------------------------------

from azure.cli.testsdk import ScenarioTest

# Data-plane commands need existing, healthy resources, so these tests point at pre-provisioned
# infrastructure instead of using ResourceGroupPreparer. Fill these in before recording.
RG = '<resource-group>'
WORKSPACE = '<workspace-name>'
PROJECT = '<project-name>'
BOOKSHELF = '<bookshelf-name>'
KNOWLEDGE_BASE = '<throwaway-knowledge-base-name>'  # deleted at the end of the bookshelf test
TOOL_ID = '/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.Discovery/tools/<tool>'
NODE_POOL_ID = ('/subscriptions/<sub>/resourceGroups/<rg>/providers/Microsoft.Discovery/'
                'supercomputers/<sc>/nodePools/<pool>')


class DiscoveryDataPlaneScenarioTest(ScenarioTest):

    def setUp(self):
        super().setUp()
        self.kwargs.update({
            'rg': RG,
            'ws': WORKSPACE,
            'proj': PROJECT,
            'bs': BOOKSHELF,
            'kb': KNOWLEDGE_BASE,
            'tool_id': TOOL_ID,
            'pool_id': NODE_POOL_ID,
        })

    # ------------------------------------------------------------------
    # Conversation (5): create, show, list, update, delete
    # ------------------------------------------------------------------
    def test_discovery_workspace_conversation(self):
        conv = self.cmd('az discovery workspace conversation create -g {rg} --workspace-name {ws} '
                        '--project-name {proj} --display-name "cli test"',
                        checks=[self.check('displayName', 'cli test')]).get_output_in_json()
        self.kwargs['conv'] = conv['name']

        self.cmd('az discovery workspace conversation show -g {rg} --workspace-name {ws} --conversation-name {conv}',
                 checks=[self.check('name', '{conv}')])
        self.cmd('az discovery workspace conversation list -g {rg} --workspace-name {ws} --project-name {proj}',
                 checks=[self.greater_than('length(@)', 0)])
        self.cmd('az discovery workspace conversation update -g {rg} --workspace-name {ws} --conversation-name {conv} '
                 '--display-name "cli test updated"',
                 checks=[self.check('displayName', 'cli test updated')])
        self.cmd('az discovery workspace conversation delete -g {rg} --workspace-name {ws} '
                 '--conversation-name {conv} --yes')

    # ------------------------------------------------------------------
    # Investigation (6) + discovery-engine (5):
    # investigation create/show/list/update/delete, operation show,
    # discovery-engine show/update/start/stop, working-memory list
    # ------------------------------------------------------------------
    def test_discovery_workspace_investigation(self):
        self.kwargs['inv'] = self.create_random_name(prefix='cliinv', length=16)

        self.cmd('az discovery workspace project investigation create -g {rg} --workspace-name {ws} '
                 '--project-name {proj} --investigation-name {inv} --display-name "cli test" --description "cli test"',
                 checks=[self.check('name', '{inv}')])
        self.cmd('az discovery workspace project investigation show -g {rg} --workspace-name {ws} '
                 '--project-name {proj} --investigation-name {inv}',
                 checks=[self.check('name', '{inv}')])
        self.cmd('az discovery workspace project investigation list -g {rg} --workspace-name {ws} '
                 '--project-name {proj}',
                 checks=[self.greater_than('length(@)', 0)])
        self.cmd('az discovery workspace project investigation update -g {rg} --workspace-name {ws} '
                 '--project-name {proj} --investigation-name {inv} --description "cli test updated"',
                 checks=[self.check('description', 'cli test updated')])

        de = '-g {rg} --workspace-name {ws} --project-name {proj} --investigation-name {inv}'
        self.cmd('az discovery workspace project investigation discovery-engine show ' + de)
        self.cmd('az discovery workspace project investigation discovery-engine update ' + de +
                 ' --system-prompt "You are a CLI test assistant."')
        start = self.cmd('az discovery workspace project investigation discovery-engine start '
                         + de).get_output_in_json()
        self.cmd('az discovery workspace project investigation discovery-engine working-memory list ' + de)
        self.cmd('az discovery workspace project investigation discovery-engine stop ' + de)

        # Take the operation ID from whichever call returns one (check step 1 output; adjust the field name).
        self.kwargs['op'] = start['operationId']
        self.cmd('az discovery workspace project investigation operation show ' + de + ' --operation-id {op}')

        self.cmd('az discovery workspace project investigation delete ' + de + ' --yes')

    # ------------------------------------------------------------------
    # Task (8): create, show, list, update, start, add-comment,
    # add-execution-history, delete
    # ------------------------------------------------------------------
    def test_discovery_workspace_task(self):
        self.kwargs['inv'] = self.create_random_name(prefix='cliinv', length=16)
        inv = '-g {rg} --workspace-name {ws} --project-name {proj} --investigation-name {inv}'
        self.cmd('az discovery workspace project investigation create ' + inv + ' --display-name "cli task test"')

        task = self.cmd('az discovery workspace project investigation task create ' + inv +
                        ' --title "cli test task" --description "cli test"',
                        checks=[self.check('title', 'cli test task')]).get_output_in_json()
        self.kwargs['task'] = task['name']
        t = inv + ' --task-name {task}'

        self.cmd('az discovery workspace project investigation task show ' + t,
                 checks=[self.check('title', 'cli test task')])
        self.cmd('az discovery workspace project investigation task list ' + inv,
                 checks=[self.greater_than('length(@)', 0)])
        self.cmd('az discovery workspace project investigation task update ' + t + ' --title "cli test task updated"',
                 checks=[self.check('title', 'cli test task updated')])
        self.cmd('az discovery workspace project investigation task start ' + t + ' --assignee id=cli-test')
        self.cmd('az discovery workspace project investigation task add-comment ' + t +
                 ' --created-by cli-test --text "cli test comment"')
        self.cmd('az discovery workspace project investigation task add-execution-history ' + t +
                 ' --summary "cli test history"')
        self.cmd('az discovery workspace project investigation task delete ' + t + ' --yes')

        self.cmd('az discovery workspace project investigation delete ' + inv + ' --yes')

    # ------------------------------------------------------------------
    # Tool runs (5): run, compute-usage show, operation list/show/cancel
    # ------------------------------------------------------------------
    def test_discovery_workspace_tool(self):
        p = '-g {rg} --workspace-name {ws} --project-name {proj}'

        self.cmd('az discovery workspace tool project compute-usage show ' + p)

        # `run` waits until the tool run finishes, so use a tool and command that complete quickly.
        run = self.cmd('az discovery workspace tool project run ' + p +
                       ' --tool-id {tool_id} --node-pool-ids "[{pool_id}]" --command "echo hello"').get_output_in_json()
        self.kwargs['op'] = run['id'].split('/')[-1]  # adjust to the field that holds the operation ID

        self.cmd('az discovery workspace tool project operation list ' + p,
                 checks=[self.greater_than('length(@)', 0)])
        self.cmd('az discovery workspace tool project operation show ' + p + ' --operation-id {op}')
        # Cancelling a finished run may return an error; if so, cancel a long-running run instead.
        self.cmd('az discovery workspace tool project operation cancel ' + p + ' --operation-id {op}')

    # ------------------------------------------------------------------
    # Knowledge base (8): list, show, update, search, start-indexing,
    # operation show, cancel-indexing, delete
    # (No create command exists, so this uses a pre-existing, throwaway knowledge base.)
    # ------------------------------------------------------------------
    def test_discovery_bookshelf_knowledge_base(self):
        bs = '-g {rg} --bookshelf-name {bs}'
        kb = bs + ' --knowledge-base-name {kb}'

        self.cmd('az discovery bookshelf knowledge-base list ' + bs, checks=[self.greater_than('length(@)', 0)])
        self.cmd('az discovery bookshelf knowledge-base show ' + kb, checks=[self.check('name', '{kb}')])
        self.cmd('az discovery bookshelf knowledge-base update ' + kb + ' --description "cli test updated"',
                 checks=[self.check('description', 'cli test updated')])
        self.cmd('az discovery bookshelf knowledge-base search ' + kb + ' --query "test"')

        indexing = self.cmd('az discovery bookshelf knowledge-base start-indexing ' + kb).get_output_in_json()
        self.kwargs['op'] = indexing['id'].split('/')[-1]  # adjust to the field that holds the operation ID
        self.cmd('az discovery bookshelf knowledge-base operation show ' + kb + ' --operation-id {op}')
        self.cmd('az discovery bookshelf knowledge-base cancel-indexing ' + kb)

        self.cmd('az discovery bookshelf knowledge-base delete ' + kb + ' --yes')
