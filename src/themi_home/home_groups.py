"""CR10b1: the home pack's tool groups (see themi.core.groups)."""

from __future__ import annotations

from themi.core.tools import ToolGroup

RECIPES = ToolGroup(
    name="recipes",
    description="the family cookbook: finding and showing recipes",
    words=(
        "recipes?|cookbook|cook|bak(?:e|ing)|ingredients?|how (?:do|to) (?:i |we |you"
        " )?make|roast|instant pot|dressing|sauce|desserts?|soup|pancakes?|lasagna|ma"
        "sala|what (?:we|i) (?:would |will |'d |'ll )?need for|shop(?:ping)? for|doub"
        "le (?:it|the)|half (?:a )?batch|(?:makes|serves) (?:about )?\\d|walk (?:me|us"
        ") through|let'?s make|step by step|cooking|https?://\\S*(?:recipe|food|kitche"
        "n|cook|bak|eat|vegan)|what (?:can|could) (?:i|we) make|with what (?:we|i) ha"
        "ve|\\bgrams?\\b|\\bweigh(?:s|ed|t|ts)?\\b|\\d\\s?g\\b"  # GW4, GW5: weights in grams
        "|cheese book"  # RC8b: a recipe book of its own, by its name
        "|\\btimers?\\b"  # WA6: a timer from chat
    ),
    examples=(
        "Can you pull up the alfredo sauce recipe?",
        "Show me the ranch dressing from our cookbook",
        "What's in the chana masala?",
        "Find something with chickpeas in the cookbook",
        "Do we have a recipe for pancakes?",
        "What desserts are in our cookbook?",
        "How long do I roast carrots for?",
        "Send me the lasagna recipe",
        "How do I make the simple parmesan?",
        "What ingredients does the biryani need?",
        "I'd like to bake snickerdoodles, what's the recipe?",
        "Pull up a soup from the recipes",
        "Send me a picture of the lasagna recipe to print",
        "Start a 6 minute timer",  # WA6
        "When does the kitchen timer go off?",  # F101f
    ),
    tools=(
        "find_recipe",
        "show_recipe",
        "weighed_gram_weight",  # GW4
        "correct_gram_weight",  # GW5
        "undo_gram_weight",
        "same_ingredient",
        "forget_gram_weight",
        "add_recipe_to_grocery_list",
        "set_recipe_yield",
        "start_cooking",
        "stop_cooking",
        "switch_recipe",  # F64e
        "cooking_note",  # CF2
        "recipe_from_link",
        "recipe_from_picture",
        "find_web_recipe",
        "save_recipe_to_cookbook",
        "cookbook_recipes_we_can_make",
        "recipe_card",  # DC10
        "start_timer",  # WA6
        "show_timers",  # F101f
    ),
    order=40,
)


PANTRY = ToolGroup(
    name="pantry",
    description="the pantry and meal ideas",
    words=(
        "pantry|fridge|freezer|meal|dinner|lunch|breakfast|\\bate\\b|eaten|snack|cook|recipe|"
        "out of|low on|"
        "running low|ran out|leftover|used (?:up|the last)|last of|finished the|picke"
        "d up|bought|got (?:some|more)|stocked|use (?:it |them )?up|using up|expir|go"
        "(?:es)? off|went off|safeway|\\bcart\\b|weekly shop"
    ),
    examples=(
        "We ran out of flour",
        "Running low on olive oil",
        "Picked up apples and bread today",
        "Is there any pasta left?",
        "What should we cook tonight?",
        "Give me a dinner idea with what we have",
        "Something easy for lunch?",
        "Finished the cereal this morning",
        "The milk went off",
        "Got more coffee beans",
        "Load up the online grocery cart from the list",
        "Just had lunch",
    ),
    tools=(
        "update_pantry",
        "show_pantry",
        "suggest_meals",
        "log_meal",
        "fill_safeway_cart",
    ),
    order=80,
)


FRIDGE = ToolGroup(  # FR1: one particular thing in a fridge or freezer to eat by a day
    name="fridge",
    description="leftovers and food in the fridges and freezers to get to, and when it's best",
    words=(
        "fridge|refrig\\w*|refridg\\w*|\\bfrig\\b|freezer|deep.?freeze|ice.?box|\\bcooler\\b"
        "|\\bdrawer\\b|\\bcheese (?:fridge|cave)|left.?overs?|use (?:it |them |this |that )?"
        "(?:soon|up)|using (?:it |them )?up|\\bripe(?:n|ns|ning)?\\b|best (?:by|before)|eat "
        "(?:it |them |this |that )?(?:by|soon|in the next)|needs? (?:using|eating)|use[ds]? by"
        "|servings? (?:left|of)|portions? (?:left|of)"
    ),
    examples=(
        "There's half a pot of chili in the fridge, good till Thursday",
        "Put the leftover curry in the freezer",
        "The pears should be ripe on Saturday",
        "What leftovers do we have?",
        "What do we have in the fridge?",
        "What's in the garage fridge?",
        "We finished the leftover noodles",
        "Tossed the old salsa",
        "Had one of the two portions of stew",
        "The chicken needs using by Wednesday",
        "Anything in the freezer we should get to?",
        "The mangoes need another day",
        "That lasagna in the fridge is mine",
    ),
    tools=("add_to_fridge", "fridge_update", "show_fridge"),
    order=85,
)


TRIPS = ToolGroup(  # VA1: a trip away, and getting ready for it
    name="trips",
    description="a trip away from home (vacation mode): the days, who's going, getting "
    "ready, and coming back",
    words=(
        "\\btrips?\\b|vacation|holiday|getaway|getting away|glamping|camping trip|out of town"
        "|(?:we're|we are|i'm|i am) (?:away|going away|back home|home|back)\\b|away (?:the|from|"
        "on|until|till|next|this)|packing for|we're back|back early|extra night"
        "|another night|pet.?sitter|house.?sitter|readiness|get(?:ting)? (?:the house )?ready"
        # EV3: "we're coming back Wednesday", "not going to Denver after all", "I'm in Denver next…"
        "|coming (?:back|home)|not going (?:to|away|after all)|just me\\b"
        "|(?:i'm|we're|i'll be|we'll be) in \\w+ (?:next|this|from|until|till|for)\\b"
    ),
    examples=(
        "We're away the 10th to the 13th",
        "Dana and I are going to La Honda Thursday to Sunday",
        "We're out of town next weekend",
        "Actually we're back Monday instead",
        "We're staying an extra night",
        "We're back!",
        "We're not going on the trip after all",
        "How's getting ready for the trip going?",
        "A pet sitter is coming while we're away",
        "We're driving, leaving at 9",
    ),
    tools=("plan_trip", "trip_update", "show_trip"),
    order=125,
)

FLIGHTS = ToolGroup(  # FL1: following a flight, to pick someone up or to catch it
    name="flights",
    description="a flight to follow: picking someone up when they land, dropping someone "
    "off, or catching our own",
    words=(
        "\\bflights?\\b|\\bfly(?:ing)?\\b|\\bflew\\b|\\blands?\\b|landing|airport|\\bplane\\b"
        "|\\b(?:pick|get|meet|collect)(?:ing)? (?:her|him|them|\\w+) (?:up|from)\\b"
        "|\\b(?:get|meet) (?:her|him|them)\\b"
        "|drop(?:ping)? (?:her|him|them|\\w+) off"
        # FL8: an airport step's time ("SFO security is more like 20"), or at the gate
        "|\\b(?:airport|tsa|(?-i:[A-Z]{3})) security\\b|\\bsecurity (?:line|takes|is more like)\\b"
        "|\\bat (?:the|our|my) gate\\b"
    ),
    examples=(
        "Mom's on UA 1532 Thursday, can you get her?",
        "My sister lands at SFO on the 24th, flight AS 1234",
        "Can you follow my flight tomorrow, HA 11?",
        "I'm dropping Dad off for his flight Saturday, WN 123",
        "We fly HA 11 on the 9th",
        "SFO security is more like 20 minutes",
        "We're at the gate",
        "Is Dad's plane on time? He's on DL 401",
        "Grandma flies into Oakland Friday on WN 2210, I'll get her",
        "Stop following the flight from Chicago",
        "Our flight home is AS 12 on Sunday, keep an eye on it",
        "Taking the kids to the airport for their 6 am flight, UA 300",
    ),
    tools=("follow_flight", "check_flight", "flight_time"),
    order=126,
)

TWO_HOMES = ToolGroup(  # HH18: a child who has two homes, linked or not
    name="two_homes",
    description="a child with two homes: whose days are whose, the next handover, and a dose "
    "given at the other home",
    words=(
        "other home|other house|hand-?over|custody|co-?parent|whose (?:day|week|weekend|night)"
        "|\\bwho has (?:him|her|them|the kids?)\\b|(?:at|to|from) (?:his|her|their) "
        "(?:mom|dad|mum|mother|father)'?s"
    ),
    examples=(
        "Whose weekend is it?",
        "Who has Ivo on Friday?",
        "When's the next handover?",
        "Is Ivo here on the 14th?",
        "When does Ivo come back?",
        "Is it my week with him?",
        "Which days are at the other home?",
        "He had Tylenol at his dad's at noon",
        "She got her antibiotic at the other house this morning",
        "Where does Ivo sleep on Christmas Eve?",
        "What time do I pick him up from the other house?",
        "Whose day is Thursday?",
    ),
    tools=("whose_days", "given_elsewhere"),
    order=119,
)

SANTA = ToolGroup(  # SN1: where he is on Christmas Eve
    name="santa",
    description="Santa on Christmas Eve: where he is, whether he should wait, and the "
    "grown-ups' jobs on his side",
    words=(
        "\\bsanta\\b|father christmas|\\bst\\.? nick|reindeer|\\bsleigh\\b|north pole"
        "|\\bstockings?\\b|christmas eve|\\bhe'?s been\\b|\\bsend him on\\b"
    ),
    examples=(
        "Where's Santa?",
        "Has Santa left the North Pole yet?",
        "When does Santa get to our house?",
        "How far away is Santa now?",
        "Is Father Christmas in London yet?",
        "Which city is the sleigh in?",
        "Santa's bringing the train set, it's in the garage",  # SN3
        "I'll do the stockings",
        "She's still up, can Santa be late?",
        "Send him on",
        "He's been",
        "What's left to do for Santa?",
        "Wren knows about Santa now",  # SN6
    ),
    tools=("where_is_santa", "santa_night", "santa_job", "santa_jobs", "santa_child"),
    order=127,
)

NEW_YEAR = ToolGroup(  # NY1: when the ball drops
    name="new_year",
    description="The New Year's Eve ball drop on the wall: when it drops, for the children and "
    "at midnight; setting the children's time, holding it, sending it down",
    words="\\bball\\b.{0,20}\\bdrop|\\bdrop.{0,20}\\bball\\b|new year'?s eve|\\bfireworks?\\b"
    "|\\bcountdown\\b|\\b(?:send|hold|let)\\b.{0,12}\\b(?:it|ball)\\b.{0,8}\\b(?:down|drop|up)\\b"
    "|\\bhold (?:it|the ball)\\b",
    examples=(
        "When does the ball drop?",
        "How long until the ball drop?",
        "What time are the fireworks on the wall?",
        "When's the kids' countdown tonight?",
        "Is the ball dropping at midnight too?",
        "Whose midnight is the early ball drop?",
        "Is there a ball drop for the children?",
        "Which city's New Year is our countdown?",
        "What time do the fireworks go off?",
        "Has the ball dropped yet?",
        "Can the ball drop at 7:00 for June tonight?",
        "Hold the ball, she's still in the bath",
        "Send the ball down, we're ready",
        "Skip the early ball drop this year",
    ),
    tools=("when_ball_drops", "ball_drop"),
    order=128,
)

STORIES = ToolGroup(  # SY1: a short story for a small child, and which are on the wall
    name="stories",
    description="Short stories for a small child: a gentle one, or one that rehearses a hard "
    "moment; keeping one, and which are on the wall",
    words="\\bstor(?:y|ies)\\b|keep it|off the wall",
    examples=(
        "Write Theo a story about leaving the park",
        "Can you make a calm story about a new babysitter?",
        "A little story about taking turns with toys, please",
        "That story's lovely, keep it",
        "A story about a hedgehog and a kite",
        "Keep it and put it on the wall",
        "Which stories are on the wall?",
        "Take the one about the haircut off the wall",
        "Make up something gentle for my nephew to listen to",
        "Put Bear Listens on the wall",
    ),
    tools=("story",),
    order=129,
)


CALLS = ToolGroup(
    name="calls",
    description="phone calls to make for them",
    words="call|phone|ring|vendor|script",
    examples=(
        "Write me a script for calling the landlord",
        "What do I say when I phone the pharmacy about a refill?",
        "Help me call the electric company about the bill",
        "I need to ring the garage about the car",
        "The phone company said they'd credit the account",
        "Called the school, they'll call back Monday",
        "Prepare me for a call with the bank",
        "Log that the vendor agreed to come Thursday",
        "Draft what to say to the moving company",
        "The plumber said next week",
        "I have to phone the clinic, can you help?",
        "Make me notes for calling customer service",
    ),
    tools=(
        "draft_vendor_call",
        "log_call_outcome",
    ),
    order=90,
)


DEVICES = ToolGroup(
    name="devices",
    description=(
        "the washer, dryer, dishwasher, robot vacuum, pet feeders, litter box, ovens and "
        "the fridge: running, done, time left, stuck, food left, last fed, sani-solution, "
        "errors, on, preheated, the fridge door, what the fridge and freezer are set to, its "
        "filters; feeding a pet from its feeder now; starting or stopping the litter "
        "box's clean and its settings; setting the fridge's temperatures and express freeze"
    ),
    words=(
        "wash(?:er|ing)?\\b|dryer|drying|dishwasher|laundry|cycle|load\\b|appliance|how"
        " (?:much )?longer|time left|still running|is it done|robot|roborock|the vacu"
        "um\\b|vacuum'?s\\b|feeders?\\b|\\bfeed\\b|dispens|kibble|been fed|fed the (?:"
        "cat|dog)s?|pet food|c"
        "at food|dog food|litter|cat ?genie|whoosh|sani.?solution|cartridge|granules?\\b|\\bo"
        "vens?\\b|preheat"
        # FX2: the fridge as an appliance (what's in it is the fridge group's)
        "|(?:fridge|freezer|refrigerator) door|door (?:is |was |been |left )*(?:open|shut|closed)"
        "|(?:fridge|freezer|refrigerator|drawer)(?:'s| is)? (?:set|temp)|set to\\b"
        "|express freeze|water filter|fresh.?air filter|how cold"
        # FX5: setting the fridge
        "|(?:set|turn|put) (?:the )?(?:fridge|freezer|refrigerator|flex drawer|drawer)"
        "|rapid freeze|express fridge"
    ),
    examples=(
        "How much longer on the wash?",
        "Is the dryer done yet?",
        "Is the dishwasher still running?",
        "Has the washer finished?",
        "Is anything running right now?",
        "Is the robot vacuum still cleaning?",
        "Where's the vacuum stuck?",
        "Has the cat been fed this morning?",
        "How much food is left in the feeder?",
        "Feed the cat",
        "Give Mochi a portion from the feeder",
        "Is the litter box working?",
        "How much sani-solution is left?",
        "Run the Whoosh",  # F63b
        "Is the fridge door shut?",  # FX2
        "What's the freezer set to?",
        "What's the flex drawer set to?",
        "How much life is left on the fridge water filter?",
        "Turn on express freeze, we just did a big shop",  # FX5
        "Set the fridge to 36",
    ),
    tools=(
        "appliance_status",
        "feed_pet",
        "name_litter_code",  # F60b
        "litter_box_clean",
        "litter_box_settings",  # F63b
        "fridge_control",  # FX5
    ),
    order=100,
)


MAINTENANCE = ToolGroup(
    name="maintenance",
    description=(
        "seasonal and long-term upkeep: filters, gutters, fertilizing, their guides and notes"
    ),
    words=(
        "maintenance|upkeep|filters?\\b|gutters?|fertili[sz]|furnace|hvac|air con|smok"
        "e (?:alarm|detector)|water heater|water softener|descal|sprinklers?|winteri["
        "sz]|chimney|septic|dryer vent|caulk|seal(?:ant|ing)? the|oil change|tyres?\\b"
        "|tires?\\b|last time we|how do (?:i|we) (?:change|clean|service)"
        "|stop tracking"  # EV3: "we sold the mower, stop tracking its oil"
    ),
    examples=(
        "The furnace filter wants changing every three months",
        "Add clearing the gutters to the maintenance list, spring and autumn",
        "We fertilize the fruit trees every six weeks from March to September",
        "Changed the fridge water filter today",
        "Cleaned the dryer vent, it was full of lint",
        "How do I flush the water heater again?",
        "What did we use on the lawn last time?",
        "When's the smoke alarm test next due?",
        "Take the pool cover off the upkeep list",
        "The sprinkler blowout is done in October only",
        "What maintenance is coming up?",
        "Add a step to the AC service: check the drain line",
    ),
    tools=(
        "set_maintenance",
        "remove_maintenance",
        "get_maintenance_guide",
        "log_maintenance",
    ),
    order=110,
)


SPENDING = ToolGroup(
    name="spending",
    description="money spent: takeout, eating out, business expenses, expense sheets",
    words=(
        "spent|spend|paid|[$€£¥₩₹]\\s?\\d|expense|budget|takeout|take-out|doordash|door dash|uber "
        "eats|eating out|ate out|restaurant|receipt|cost|spreadsheet|sheet|mileage|miles|"
        "reimburs|track what"
        "|(?:was|that's) for (?:work|business)\\b|duplicate"  # EV3: about one logged
    ),
    examples=(
        "We spent $30 on burgers",
        "Got takeout tonight, $45",
        "How much have we spent eating out?",
        "What's our takeout total this month?",
        "That dinner was a work expense",
        "Mark the coffee as business",
        "Delete the pizza from spending",
        "That charge was logged twice",
        "Paid $18 for delivery",
        "Are we over our eating out budget?",
        "Lunch out with a client, $60",
        "Show me what we spent this week",
        "Start a sheet for business travel",
        "Add a mileage tab to the business spreadsheet",
        "About $40 on paint for the kitchen project, pretty sure",
        "The Merit one is right",
        "Send me the travel sheet for October",
        "Put the kitchen project in Google Sheets",
    ),
    tools=(
        "log_spending",
        "spending_summary",
        "mark_business_expense",
        "remove_spending",
        "make_expense_sheet",
        "change_expense_sheet",
        "add_expense",
        "verify_expense",
        "move_expense",
        "expense_summary",
        "send_expense_sheet",
        "put_in_google_sheets",
    ),
    order=120,
)


MUSIC = ToolGroup(
    name="music",
    description="their own music on Spotify: playing, pausing, stopping after this song",
    words=(
        "spotify|playlist|\\bsong|\\balbum|\\bmusic\\b|play (?:some|my|the)\\b|pause (?:th"
        "e|my) (?:music|spotify|song)|put on (?:some|my)|keep playing"
    ),
    examples=(
        "Play my focus playlist on Spotify",
        "Put on some jazz",
        "Pause the music",
        "Play the Abbey Road album",
        "Can you play my running playlist?",
        "Stop the song",
        "Put on something calm on Spotify",
        "Play some instrumental music",
        "Start my morning playlist",
        "Pause Spotify for a minute",
        "Play that new Taylor Swift album",
        "Music please, something upbeat",
        "Stop after this song",  # MU1
        "Stop the music after the next two songs",
        "Never mind, keep playing",
    ),
    tools=(
        "play_music",
        "pause_music",
        "stop_music_after",
        "cancel_music_watch",
    ),
    order=130,
)


BODY_DOUBLE = ToolGroup(
    name="body_double",
    description="body double sessions: quiet company, sprints, step by step",
    words=(
        "body.?doubl|sit with me|keep me company|company while|pomodoro|sprints?\\b|wo"
        "rk (?:alongside|with me)|stay with me while|focus session|while i (?:work|do"
        ")|quiet instead|step by step instead|always use (?:pomodoro|sprints|quiet)|\\"
        "blofi\\b|lo-fi|brown noise|play (?:some )?(?:rain|piano)"
        "|\\badmin\\b|kind of (?:job|task)"  # EV3: what sort of job something is
    ),
    examples=(
        "Can you sit with me while I sort the paperwork?",
        "Body double me through the dishes",
        "Pomodoro the garage clean-out",
        "Keep me company while I write the report",
        "I need some company while I study",
        "Let's do sprints on the inbox",
        "Stay with me while I fold the clothes",
        "Work alongside me for an hour on the essay",
        "Quiet company for 45 minutes please",
        "Switch to sprints",
        "Quiet instead",
        "Start a focus session on the budget",
    ),
    tools=(
        "start_body_double",
        "switch_body_double_mode",
        "end_body_double",
        "set_body_double_default",
        "set_job_category",
        "redo_step_picture",
        "send_step_picture",
        "choose_session_sound",
    ),
    order=140,
)
