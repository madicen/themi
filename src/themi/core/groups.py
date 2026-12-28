"""Tool groups (CR8b): which tools go together, and the words that call for them.

A message gets the core tools and the groups its words (or the last few messages') call
for; `more_tools` brings in another mid-turn (P1, F33b). Each module registers the groups
its tools are in (`Module.tool_groups`), so a group without its modules isn't offered.
The settings group is the core's (`themi.core.tools.SETTINGS`).

Examples are for the embedding router (P7a): written fresh, never a routing case and never
the family's own words. The order is the order groups are offered in.
"""

from __future__ import annotations

from themi.core.tools import ToolGroup

SCHEDULES = ToolGroup(
    name="schedules",
    description=(
        "repeating chores, plans, importance, check-in reviews, splitting tasks and putting "
        "them back together"
    ),
    words=(
        "every|each|daily|weekly|monthly|repeat|schedule|plan|miles|km|minutes|weeks?"
        "|twice|once a|important|urgent|priority|check.?in|sunset|routine|always|remi"
        "nd|(?:mon|tues|wednes|thurs|fri|satur|sun)days|evenings|mornings|nights|week"
        "ends|split|steps?\\b|parts?\\b|break (?:it |that )?(?:up|down)"
        # F44d: "recombine them", "merge the parts back", "as subtasks", "one task again"
        "|recombine|merge|back together|subtasks?|one task again"
        # F42f (bug #206): "Erin's run summary", "a picture of my run"
        "|step.?up|(?:run|running|walk|push.?ups?)'?s?\\W+(?:plan|summary|progress|picture)"
        "|picture of (?:\\w+'s |my |her |his )?(?:run|walk)"
        "|matters?\\b|bump (?:it |this |that )?up"  # F81c: "this one really matters"
        # EV3: "the transfer can slide", "that one's a medicine"
        "|can (?:slide|wait)|big deal|no rush|medicines?\\b|medication|prescription"
    ),
    examples=(
        "Make this chore repeat every Monday",
        "The gutters need doing twice a year",
        "Change the dishes task to every other day",
        "Stop repeating the lawn task",
        "Mowing the lawn is a weekly thing",
        "That bill is important, there's a penalty if it's late",
        "This task matters more than the others",
        "Raise the importance of filing the taxes",
        "Increase my run by half a mile each week",
        "Show me a picture of Erin's run plan",  # F42f
        "Can I see my run summary?",
        "Start at ten push-ups and add two a week",
        "Check in with me about the garden every few days",
        "Make it repeat on the first of the month",
        "Split the cat box task up, I'll do the first part",
    ),
    tools=(
        "set_task_schedule",
        "set_task_plan",
        "show_step_plan",  # DC11
        "set_task_importance",
        "set_check_in_reviews",
        "set_task_medicine",
        "split_task",
        "unsplit_task",
    ),
    order=10,
)


# F43a (bug #207): the to-dos in a picture, all added at once. Every picture turn offers it
# (PICTURE_GROUPS), so the words only matter for a follow-up after the picture.
TASK_PICTURES = ToolGroup(
    name="task_pictures",
    description="adding the to-dos in a picture they sent",
    words=(
        "(?:these|those|this list of) (?:tasks|to.?dos|chores)\\b"
        "|pull (?:these|those|them|this|it) in"
    ),
    examples=(
        "Can you add these to-dos from my screenshot?",
        "Pull these tasks in for me",
        "Put this list of to-dos on my list",
        "Add everything in this photo as tasks",
        "These are the jobs for this weekend, add them",
        "Make tasks out of this checklist",
        "Here's my to-do app, copy it over",
        "Bring those tasks over from the picture",
        "Add the items in this note to my tasks, with their sub-items",
        "Take this list and make each one a task for my partner",
    ),
    tools=("tasks_from_picture",),
    order=15,
)


CALENDAR = ToolGroup(
    name="calendar",
    description="calendar events, day summaries, drive times, blocking time, the weather",
    words=(
        "calendar|appointment|meeting|event|today|tomorrow|tonight|yesterday|(?:morni"
        "ng|afternoon|evening)(?!s?\\s+routines?)|day look|what'?s on|monday|tuesday|w"
        "ednesday|thursday|friday|saturday|sunday|weekend|drive|leave|traffic|block|t"
        "ime for|find (?:me )?time|summary|my week|the week|week ahead|weather|forecast|"
        "rain|snow|umbrella|my day\\b|morning picture"  # F42g: show_day
        "|fit (?:it |this |that )?in|when could"  # F81c: "when could I fit in …"
        # EV3: "I like to be early for recitals", "it takes 10 minutes to park"
        "|\\bearly\\b|\\bpark(?:ing)?\\b|settle in|get (?:somewhere|there)"
        r"|\bgas\b|directions|(?:google|apple) maps?|maps? link|link to (?:the )?map"  # F101e
        # F83f (bug #339): an errand with a clock time
        r"|(?:pick(?:ing)? up|drop(?:ping)? off|pick (?:him|her|them) up)\b[^.?!\n]*\bat \d"
        # F108: "I'm leaving now", "heading out", "we're off"
        r"|\bleaving\b|\b(?:head|heading|headed) (?:out|over)\b|\bon (?:my|our) way\b"
        r"|\bwe.?re off\b|\b(?:I|we)(?:.ve)? (?:just |already )?left\b"
        r"|\b(?:departure|leave|leaving) card\b"  # F110b
        r"|\baddress (?:for|of|is)\b"  # F111b: "the address for SFO is ..."
        # F114f (reply 850): "each weekday next week I have PHP from 9:30 to 3:30"
        r"|\bnext week\b|\bweekdays?\b|\bfrom \d{1,2}(?::\d\d)? ?(?:[ap]m )?to \d"
    ),
    examples=(
        "What's on my calendar today?",
        "Do I have anything Friday afternoon?",
        "Give me a rundown of my day",
        "What got done yesterday?",
        "Add a doctor's visit next Tuesday at ten",
        "Put the school concert on the family calendar",
        "Push the meeting back an hour",
        "Put it at the same place as last Tuesday's appointment",  # F71b
        "Remove the dinner reservation from the calendar",
        "How long would it take to drive to the airport?",
        "When should I leave to get there by noon?",
        "I'm heading out to the appointment now",  # F108
        "Put the leave card for the dentist up on the wall",  # F110b
        "I like five minutes to settle in when I get somewhere",  # PW1
        "Parking at the hospital takes fifteen minutes",  # PW2
        "Find me a free hour this week for the taxes",
        "Set aside Sunday afternoon for meal prep",
        "What's coming up next week?",
        "Show me my week",
        "What's the weather like?",
    ),
    tools=(
        "add_calendar_event",
        "change_calendar_event",
        "delete_calendar_event",
        "merge_calendar_events",
        "unskip_email_sender",
        "day_summary",
        "drive_time",
        "open_in_maps",  # F101e
        "say_leaving",  # F108
        "show_leave_card",  # F110b
        "set_event_early",  # F62b
        "set_time_to_settle",  # PW1
        "set_place_parking",  # PW2
        "block_time_for_task",
        "find_time_for_task",
        "show_week",  # DC6
        "show_weather",  # DC8
        "show_day",  # F42g
        "set_morning_text",  # F49g
    ),
    order=20,
)


WEB = ToolGroup(
    name="web",
    description="searching the web, reading a web page",
    words=(
        "look (?:\\w+ ){0,3}up|search|google|online|on the web|internet|website"
        "|find out|still (?:open|practi[cs]ing|in business|working)|phone number|open"
        "ing hours|reviews?"
        # F61b (reply 560): when a place opens or closes, or its hours
        r"|when does .{1,60}? (?:open|close)|\b(?:open|close)s? (?:today|tonight|tomorrow"
        r"|at|on (?:mon|tue|wed|thu|fri|sat|sun)\w*)"
        r"|(?:store|shop|business|closing|pharmacy|holiday) hours"
        r"|hours (?:for|of|today|tonight|tomorrow|on)"
        r"|(?-i:\w+ by [A-Z]\w+ [A-Z]\w+)"  # EV3: just a book's title and author
    ),
    examples=(
        "Can you look up whether Dr. Scheinbach is still practicing?",
        "Search online for the vet's opening hours",
        "What's the phone number for Contemporary Dental in San Mateo?",
        "Find out if the farmers market is open on Sundays",
        "Google the reviews for that plumber",
        "Is the Thai place on El Camino still in business?",
        "Look up how long to cook farro",
        "Check the website for the library's holiday hours",
        "Search for kid-friendly hikes near Mountain View",
        "Can you find the recall notice for our car seat online?",
        "What does the internet say about rosemary for cats?",
        "Look it up: when does daylight saving end this year?",
        "When does the CVS on Showers Drive close today?",
        "Is Trader Joe's open tomorrow?",
    ),
    tools=(
        "search_web",
        "read_web_page",
    ),
    order=30,
)


USAGE = ToolGroup(  # UC4: admins only (the tool is offered in an admin's conversation)
    name="usage",
    description="how much Themi has used against the free-tier limits",
    words=(
        "usage|quota|free tier|rate limit|how much (?:have we|did we|has themi)"
        "|(?:spent|spend|spending) on (?:ai|gemini|claude)|near (?:the|our) (?:\\w+ )?limit"
    ),
    examples=(
        "How are we doing on usage this month?",
        "Are we close to the Gemini limit?",
        "How much have we spent on AI?",
        "Show me the quota picture",
        "Did we hit any rate limits today?",
        "How many calls has the dishwasher used today?",
        "Are any of the services refusing us?",
        "What's left of the search credits?",
        "Usage picture please",
        "Have we gone over a limit anywhere?",
    ),
    tools=("show_usage",),
    order=175,
)

LISTS = ToolGroup(
    name="lists",
    description="named lists, the wall's lists, usual stores",
    words=(
        "list|packing|ideas|tick|cross|check off|clear|things to cook|store|amazon|ta"
        "rget|costco|home depot"
        "|somewhere to keep|a place to (?:keep|put)|keep track of"  # F81c
        "|\\bpacked\\b"  # EV3: "we've packed the chargers"
    ),
    examples=(
        "Make a list for the camping trip",
        "What lists do I have?",
        "Add a tent to the camping list",
        "Cross the batteries off the list",
        "Clear the finished items off my to-read list",
        "Remove the lantern from the camping list",
        "Get rid of the holiday list",
        "Show the camping list on the wall screen",
        "We usually buy printer ink from the office supply store",
        "Start a list of birthday gift ideas",
        "Tick off everything I already packed",
        "What's on my wish list?",
    ),
    tools=(
        "create_list",
        "add_to_list",
        "tick_list_items",
        "remove_from_list",
        "change_list_item",  # F80g
        "show_lists",
        "delete_list",
        "put_list_on_wall",
        "set_usual_store",
    ),
    order=50,
)


WALL = ToolGroup(
    name="wall",
    description="the Cozyla wall: chore chart, routines, to-do lists",
    words="wall|cozyla|chart|chore|routine|picture|graphic",  # F42g: tasks, routines
    examples=(
        "Put flossing in my night routine",
        "What's in my morning routine?",
        "Add feeding the fish to the afternoon routine",
        "Show the dusting task on the chore chart",
        "Put the trash task on the wall's to-do list",
        "How many chores show on the chart at once?",
        "Show two chores at a time on the board",
        "Swap today's chore for another one",
        "I don't want that chore today, pick a different one",
        "Is laundry on the chore chart?",
        "Take the mirror cleaning off the board",
        "What's on the wall today?",
        "Move the vacuum water item to my chore chart",  # F32b: an item onto the chart
        "Can you move it to my chores?",
        "Show me the chore chart",
        "Show me my tasks as a picture",  # F42g
        "My routines as a graphic",
    ),
    tools=(
        "put_task_on_wall_list",
        "put_task_on_chore_chart",
        "set_chore_chart_limit",
        "change_chore_chart",
        "add_to_wall_routine",
        "show_routine",
        "show_routines",
        "set_routine",
        "remove_routine",
        "add_routine_item",
        "remove_routine_item",
        "tick_routine_item",
        "show_chore_chart",  # DC9
        "show_tasks_picture",  # F42g
        "show_routines_picture",
    ),
    order=60,
)


# CR21b: the routines' tools are in this group too; the standard modules call it this.
ROUTINES = WALL
