from ..agent.plan_agent import PlannerAgent

if __name__ == '__main__':
    agent = PlannerAgent(llm=None, tools=[])
    task = "请帮我写一个python函数"
    
    plan = agent.clear_user_intent(task)
    print(plan)
    
    
    