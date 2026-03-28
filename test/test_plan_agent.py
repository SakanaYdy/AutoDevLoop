from ..agent.plan_agent import PlannerAgent

if __name__ == '__main__':
    agent = PlannerAgent(llm=None, tools=[])
    task = "编写一个贪吃蛇演示项目 使用python语言"
    
    user_intent = agent.clear_user_intent(task)
    
    print(user_intent)
    
    plan = agent.plan(user_intent)
    
    print(plan)
    
    
    