"""Word lists used by Step 3b to recognise what a column means. Plain data, no logic.

Kept small and general on purpose: Indian states and large cities, the world's
countries, common given names, and well-known ordered scales. Small places that
appear only in our own test files are left out, so the tests aren't graded against
a list built from their answers. Overlap that remains is common knowledge (the
Indian education ladder 10th/12th/Graduate also appears in test file 11).
"""

INDIAN_STATES = {
    "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat", "haryana",
    "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh", "maharashtra", "manipur",
    "meghalaya", "mizoram", "nagaland", "odisha", "orissa", "punjab", "rajasthan", "sikkim", "tamil nadu",
    "telangana", "tripura", "uttar pradesh", "uttarakhand", "west bengal", "delhi", "jammu and kashmir",
    "ladakh", "puducherry", "chandigarh", "lakshadweep", "andaman and nicobar islands",
    "dadra and nagar haveli and daman and diu",
}

INDIAN_CITIES = {
    "mumbai", "delhi", "new delhi", "bengaluru", "bangalore", "chennai", "kolkata", "hyderabad", "pune",
    "ahmedabad", "jaipur", "lucknow", "kanpur", "nagpur", "indore", "thane", "bhopal", "visakhapatnam",
    "patna", "vadodara", "ghaziabad", "ludhiana", "agra", "nashik", "faridabad", "meerut", "rajkot",
    "varanasi", "srinagar", "aurangabad", "dhanbad", "amritsar", "allahabad", "prayagraj", "ranchi",
    "howrah", "coimbatore", "jabalpur", "gwalior", "vijayawada", "jodhpur", "madurai", "raipur", "kota",
    "guwahati", "chandigarh", "solapur", "mysuru", "mysore", "bhubaneswar", "cuttack", "jamshedpur",
    "noida", "gurugram", "gurgaon", "kochi", "cochin", "thiruvananthapuram", "trivandrum", "kozhikode",
    "thrissur", "ernakulam", "dehradun", "shimla", "puri", "gaya", "udaipur", "surat", "mangaluru",
    "mangalore", "tiruchirappalli", "salem", "bareilly", "aligarh", "moradabad", "jalandhar", "bikaner",
    "warangal", "guntur", "nellore", "belagavi", "hubli", "dharwad", "siliguri", "durgapur", "asansol",
    "bokaro", "rourkela", "sambalpur",
}

COUNTRIES = {
    "afghanistan", "albania", "algeria", "andorra", "angola", "argentina", "armenia", "australia", "austria",
    "azerbaijan", "bahamas", "bahrain", "bangladesh", "barbados", "belarus", "belgium", "belize", "benin",
    "bhutan", "bolivia", "bosnia and herzegovina", "botswana", "brazil", "brunei", "bulgaria", "burkina faso",
    "burundi", "cambodia", "cameroon", "canada", "chad", "chile", "china", "colombia", "congo", "costa rica",
    "croatia", "cuba", "cyprus", "czech republic", "czechia", "denmark", "djibouti", "dominican republic",
    "ecuador", "egypt", "el salvador", "estonia", "eswatini", "ethiopia", "fiji", "finland", "france",
    "gabon", "gambia", "georgia", "germany", "ghana", "greece", "guatemala", "guinea", "guyana", "haiti",
    "honduras", "hong kong", "hungary", "iceland", "india", "indonesia", "iran", "iraq", "ireland", "israel",
    "italy", "jamaica", "japan", "jordan", "kazakhstan", "kenya", "kuwait", "kyrgyzstan", "laos", "latvia",
    "lebanon", "lesotho", "liberia", "libya", "liechtenstein", "lithuania", "luxembourg", "madagascar",
    "malawi", "malaysia", "maldives", "mali", "malta", "mauritania", "mauritius", "mexico", "moldova",
    "monaco", "mongolia", "montenegro", "morocco", "mozambique", "myanmar", "namibia", "nepal",
    "netherlands", "new zealand", "nicaragua", "niger", "nigeria", "north korea", "north macedonia",
    "norway", "oman", "pakistan", "panama", "papua new guinea", "paraguay", "peru", "philippines", "poland",
    "portugal", "qatar", "romania", "russia", "russian federation", "rwanda", "saudi arabia", "senegal",
    "serbia", "seychelles", "sierra leone", "singapore", "slovakia", "slovenia", "somalia", "south africa",
    "south korea", "korea", "south sudan", "spain", "sri lanka", "sudan", "suriname", "sweden",
    "switzerland", "syria", "taiwan", "tajikistan", "tanzania", "thailand", "togo", "trinidad and tobago",
    "tunisia", "turkey", "turkiye", "turkmenistan", "uganda", "ukraine", "united arab emirates", "uae",
    "united kingdom", "uk", "great britain", "england", "scotland", "wales", "united states",
    "united states of america", "usa", "us", "uruguay", "uzbekistan", "venezuela", "vietnam", "viet nam",
    "yemen", "zambia", "zimbabwe",
}

WORLD_REGIONS = {
    "africa", "asia", "europe", "north america", "south america", "latin america", "oceania", "antarctica",
    "middle east", "apac", "emea", "latam", "mea", "north", "south", "east", "west", "central",
    "north-east", "north east", "northeast", "south-east", "southeast", "north-west", "northwest",
    "south-west", "southwest",
}

PLACES = INDIAN_STATES | INDIAN_CITIES | COUNTRIES | WORLD_REGIONS

# Common given names (Indian and international), lower case. Used only as supporting
# evidence that a column of capitalised words holds people's names.
GIVEN_NAMES = {
    "aarav", "aditya", "ajay", "akash", "amit", "anand", "anil", "anita", "anjali", "ankit", "anup", "arjun",
    "arun", "ashok", "deepak", "divya", "gaurav", "geeta", "harish", "ishaan", "kabir", "karan", "kavya",
    "krishna", "kumar", "lakshmi", "manish", "meera", "mohan", "nikhil", "nisha", "pooja", "prakash",
    "priya", "rahul", "raj", "rajesh", "ramesh", "ravi", "rekha", "riya", "rohan", "rohit", "sachin",
    "sanjay", "saanvi", "sandeep", "sneha", "sunil", "suresh", "sunita", "vikram", "vinod", "vivaan",
    "diya", "neha", "shreya", "ananya", "aisha", "farhan", "imran", "salman", "zoya", "fatima",
    "james", "john", "robert", "michael", "william", "david", "richard", "joseph", "thomas", "charles",
    "christopher", "daniel", "matthew", "anthony", "mark", "donald", "steven", "paul", "andrew", "joshua",
    "kenneth", "kevin", "brian", "george", "edward", "ronald", "timothy", "jason", "jeffrey", "ryan",
    "jacob", "gary", "nicholas", "eric", "jonathan", "stephen", "larry", "justin", "scott", "brandon",
    "frank", "benjamin", "gregory", "samuel", "raymond", "patrick", "alexander", "jack", "dennis", "jerry",
    "henry", "peter", "adam", "harry", "oliver", "charlie", "alice", "mary", "patricia", "jennifer", "linda",
    "elizabeth", "barbara", "susan", "jessica", "sarah", "karen", "nancy", "lisa", "betty", "margaret",
    "sandra", "ashley", "kimberly", "emily", "donna", "michelle", "dorothy", "carol", "amanda", "melissa",
    "deborah", "stephanie", "rebecca", "sharon", "laura", "cynthia", "kathleen", "amy", "shirley", "angela",
    "helen", "anna", "brenda", "emma", "olivia", "sophia", "isabella", "mia", "charlotte", "amelia",
    "grace", "lucy", "kate", "jane", "julia", "maria", "anne", "ann", "claire", "rose", "ruth", "martin",
    "luis", "carlos", "jose", "juan", "miguel", "pedro", "ahmed", "mohammed", "muhammad", "ali", "omar",
    "hans", "karl", "pierre", "jean", "marie", "ivan", "yuki", "hiroshi", "wei", "li", "chen",
}

# Ordered scales, lowest first. A text column whose values all belong to one scale is
# ordinal, and the scale gives the order.
ORDERED_SCALES = [
    ["very low", "low", "medium", "high", "very high"],
    ["low", "moderate", "high"],
    ["low", "normal", "high", "urgent", "critical"],
    ["very dissatisfied", "dissatisfied", "neutral", "satisfied", "very satisfied"],
    ["strongly disagree", "disagree", "neutral", "agree", "strongly agree"],
    ["never", "rarely", "sometimes", "often", "always"],
    ["very poor", "poor", "fair", "average", "good", "very good", "excellent"],
    ["minor", "moderate", "major", "critical"],
    ["xs", "s", "m", "l", "xl", "xxl"],
    ["small", "medium", "large", "extra large"],
    ["primary", "secondary", "higher secondary", "graduate", "postgraduate", "doctorate"],
    ["illiterate", "primary", "middle", "10th", "12th", "graduate", "postgraduate", "phd"],
    ["beginner", "intermediate", "advanced", "expert"],
    ["junior", "mid", "senior", "lead", "principal"],
]

YES_NO = [{"yes", "no"}, {"y", "n"}, {"true", "false"}, {"t", "f"}, {"1", "0"}]

GENDER = {"male", "female", "m", "f", "man", "woman", "men", "women", "boy", "girl", "other", "transgender",
          "non-binary", "nonbinary", "unknown"}

# Words that belong to a known category vocabulary. Such a value is never taken for a
# place, even when a place shares the name ('Male' is also the capital of the Maldives).
CATEGORY_WORDS = GENDER | {w for pair in YES_NO for w in pair} | {w for scale in ORDERED_SCALES for w in scale}
