import argparse,json
from pathlib import Path
from arena.engine import run_match
from arena.bot_types import ScriptBot,RuleBot,HttpAgentBot
from bots.script_example import decide
ROOT=Path(__file__).resolve().parent

def main():
    parser=argparse.ArgumentParser(description='AI Bot Arena v0.1')
    parser.add_argument('--agent-url',help='Loopback HTTP POST endpoint for live agent, e.g. http://127.0.0.1:8765/decide')
    parser.add_argument('--matches',type=int,default=1)
    parser.add_argument('--seed',type=int,default=1)
    parser.add_argument('--ticks',type=int,default=400)
    parser.add_argument('--interval',type=int,default=5)
    args=parser.parse_args()
    if args.matches<1 or args.interval<1 or args.ticks<1: parser.error('matches, ticks and interval must be positive')
    logs=ROOT/'logs'; logs.mkdir(exist_ok=True)
    rules=(ROOT/'bots'/'rules_ja.txt').read_text(encoding='utf-8').splitlines()
    bots=[HttpAgentBot(args.agent_url) if args.agent_url else ScriptBot(decide),RuleBot(rules)]
    results=[]
    for i in range(args.matches):
        arena,result=run_match(bots,seed=args.seed+i,max_ticks=args.ticks,interval=args.interval)
        path=logs/f'match_{args.seed+i}.jsonl'
        with path.open('w',encoding='utf-8') as f:
            for event in arena.events: f.write(json.dumps(event,ensure_ascii=False)+'\n')
        with (logs/f'actions_{args.seed+i}.jsonl').open('w',encoding='utf-8') as f:
            for action in arena.actions: f.write(json.dumps(action,ensure_ascii=False)+'\n')
        print(f'Match {i+1}: winner={result["winner"]} base_hp={result["base_hp"]} ticks={result["ticks"]} log={path}')
        results.append(result)
    (logs/'summary.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
if __name__=='__main__': main()
