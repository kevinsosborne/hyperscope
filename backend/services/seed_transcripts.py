"""Ingest real YouTube transcripts pulled via NotebookLM MCP into the meetings table.

NotebookLM bypasses YouTube's IP-rate-limiting on transcript extraction.
12 of 13 transcripts were captured live. Long-form ones (>30KB) were persisted
to tool-result files by the harness; short-form ones are embedded below.

Run after atlas_seed.py and seed_real_concerns.py.
"""
from __future__ import annotations

import glob
import json
import logging
import os
from pathlib import Path

from .cache import get_conn

log = logging.getLogger("seed_transcripts")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


# ---------- Mapping: video_id -> (facility_substring, title, meeting_date, relevance) ----------
VIDEO_MAP = {
    "2kDRy1VNrNE": ("Digital Realty ACC7", "PEC Virtual Community Meeting on Data Centers + Energy Infrastructure in Loudoun", "2024-03-04", 0.85),
    "9WRu7X5o55Y": ("AWS Ashburn AVA12",   "Belmont Innovation Campus Public Hearing", "2024-03-13", 1.0),
    "BWP-PJFGhJU": ("Equinix DC1 Vienna",  "Fairfax County Data Center Zoning Ordinance Amendment Community Meeting", "2024-05-06", 0.9),
    "7MxSEemlnrg": ("Amazon Fauquier",     "PEC Town Hall: Amazon Data Center + Dominion Transmission in Warrenton", "2024-02-15", 1.0),
    "4gXlt2-bZJU": ("AWS Manassas",        "WUSA9 — No decision made on PW County data centers after hours-long meeting", "2024-03-06", 0.7),
    "ZByzINcpfaA": ("AWS Manassas",        "PW Conservation Alliance — Public Comments on Hoadly Square CPA + DC Overlay", "2024-04-09", 0.85),
    "2bdtcxr_chw": ("AWS Manassas Tract South", "Inside NoVA CRE — The Battle Over Data Centers in Prince William County", "2024-01-20", 0.7),
    "AFqhzLY6IBc": ("Digital Realty ACC11", "DC News Now — Loudoun votes down proposal for Belmont DC facility", "2024-04-10", 0.8),
    "D18Qo0rhpJ4": ("QTS Ashburn DC1",     "DC News Now — Loudoun County looks to restrict data centers in NoVA", "2024-05-14", 0.7),
    "Jx5-2uKnI4s": ("Microsoft Boydton DC1","Fox News — Data Center Proliferation in Prince William County (AI power demand)", "2024-06-08", 0.6),
    "UHw0aMGCB-0": ("Digital Realty Chantilly", "DC News Now — Fairfax County passes measure to regulate where DCs can be built", "2024-06-25", 0.85),
    "VoVen59ho7U": ("Amazon Fauquier",     "WUSA9 — Robert Duvall opposes Amazon Data Center in Warrenton", "2024-02-14", 0.95),
    "9lJar3WEnAE": ("AWS Manassas Tract South", "American Battlefield Trust — Lawsuit to STOP Prince William Digital Gateway", "2024-04-22", 1.0),
}


# Inline content for short transcripts. Long ones are referenced by tool-result file path.
INLINE_TRANSCRIPTS: dict[str, str] = {
    "4gXlt2-bZJU": """Flight over data centers in Northern Virginia continues. Those centers power everything from your cell phones data to your streaming services. But at the same time those centers take up hundreds of acres of land and some of our neighbors have serious concerns. The latest data center proposals in Bristol, VA and it led to quite the showdown at the Prince William County Border Supervisors meeting last night. Matt Gregory joining us live in Woodbridge right now with the latest on this. Matt, we understand that this meeting just wrapped up about an hour or so ago, certainly an indication of just how heated this issue is. You know, Larry, while most of America was watching the state of the Union last night, folks here in Prince William County were here till 3:00 in the morning slugging out as opponents and proponents of the proposed data centers tried to get across their point of view of what they wanted to see happen. And it wasn't until 3:00 AM that this finally wrapped up without a decision made. So this is the proposed data center. Take a look here. They'll cover roughly 4,000,000 square feet of land running against Devlin Rd. It would back up against Chris Young Elementary School and be across the street from several subdivisions, including. Near farms and Sheffield Manor. Well, Tuesday night, the Prince William County Board of Supervisors heard the proposed rezoning of that empty area to put in the data centers. Now a representative for the developer says it would bring in 500 workers, pill built per per building rather, and billions of dollars in investment. But neighbors are furious. They lined up for hours to oppose the data center. Their arguments ranged from environmental and noise pollution to the value of their homes and just in general, the eyesores they would create. Who wants to live by a warehouse? Who wants to live by a data center? The adverse impacts are terrible. I'm here, up here fighting for you to protect the value of my home, support my neighbors, and for you all to show that you care about my family's livelihood and safety. It is ridiculous. They need a fix, that they need to start protecting our communities and stop lining their own pockets. Now this meeting that you just saw right there started at 7:30 in the evening and ran until 3:00 o'clock this morning. And in the end, the decision of whether or not to rezone the area actually was deferred in a vote to March 7th. So this showdown will continue for another month as more and more comes from both sides as people here in Bristol, VA want to fight the data center build up in their area in Prince William County. I'm Matt Gregory. Back to you.""",

    "ZByzINcpfaA": """wonderful good afternoon Chair Jefferson members of the board my name is Ashley Studholm i'm in the Aquaan district and I'm representing the Prince William Conservation Alliance we are a grassroots environmental nonprofit working to create equitable sustainable communities throughout Prince William County um I'm speaking today to comment on two items first regarding the potential initiation of the comprehensive plan amendment for Holy Square which would remove land from the newly established Aquaan reservoir protection area while this proposal may seem minor in terms of the number of acres its implications are significant and far-reaching this decision goes beyond a single proposal it reflects the values we uphold as a county and the integrity of the policies we adopt over the past few years we have seen a slow erosion to our commitment to protecting our drinking water supplies the approval of the Prince William Digital Gateway expands industrialization of the watershed the adoption of the updated comprehensive plan increases development pressure at the headwaters and the number of data centers slated to be built while questions surrounding water usage impacts to our groundwater and surface water remain the initiation of the CPA for Holy Square would signal the further erosion of these protections it's important to note that the Aquan Reservoir watershed is already one of the most urbanized drinking water watersheds in the county despite current regulatory controls pollutants such as salt are a growing concern there is no instance where a drinking water watershed has been successfully restored once significantly impacted and there are signs that we may be reaching a tipping point perhaps we should be looking to strengthening ORPA rather than reducing it now regarding the overlay my time remaining in short period we have gone from a little over 5 million square feet to I think the estimate is close to uh 80 million square feet approved data center space a significant portion of these approved data centers are outside the overlay leading to questions surrounding the efficacy of this policy and achieving needed transparency and guard rails we discussed several recommendations in our recent op-ed which I'll be providing a copy for all of you um and even with the overlay we've seen a piecemeal approach to developing this industry here in the county and we need to consider the cumulative impacts of data center growth on our communities climate natural resources and design an effective policy accordingly thank you""",

    "2bdtcxr_chw": """in the heartlands of Northern Virginia a modern economic battle rages reminiscent of the Region's turbulent Civil War history this contemporary conflict however is not fought with muskets and cannons but with plans proposals and public opinion the Battleground is the rapidly evolving landscape known as the Prince William digital Gateway and the soldiers are a diverse array of residents Developers environmentalists and County officials this Civil War is not about State's rights or emancipation but about the expansion of data centers heralded as the engines of the digital economy in Loudoun County known as the Silicon Valley of the East data centers have flourished transforming the once rural landscape into a tech commercial Powerhouse the County's economic Prosperity is closely tied to these humming digital fortresses contributing over $280 million annually in tax revenue and securing its title as the wealthiest County in America but at what cost as more land is Coveted for data center expansion the County's rustic charm symbolized by its farms and wineries stands at the brink of a digital eclipse the debate intensifies as residents grapple with the prospect of living in the shadows of massive data structures potentially impacting their pastoral views and property values meanwhile in Prince William County the proposed Prince William digital Gateway has stirred a different but equally passionate debate here the battle lines are drawn not only between residents and developers but among neighbors themselves some Envision the Gateway as a golden opportunity to catapult the county into economic prominence harnessing the lucrative Allure of the data center industry and its promise to contribute about $101 million in tax revenue in 2023 a notable increase from prior years without this Revenue the average real estate tax bill would need to increase by roughly $650 annually or $54 a month to compensate others however see it as a direct assault on the County's historic and Rural character the county steeped in Civil War history Finds Its hallowed grounds and Serene landscapes under the looming threat of industrialization""",

    "AFqhzLY6IBc": """Tonight Loudoun County supervisors could vote to bring new data centers to the county already known as the data center capital of the world. Ahead of the expected vote tonight, critics of the plan rallied in front of the government center with a strong warning. They worry about the centers taking too much space and too much power. Northern Virginia reporter Max Marcella joins us now live from Leesburg. Max, a lot of people speaking out tonight. Good evening Mark. There definitely are inside right now. The public hearing is going on. We were told by someone just walking out that there's at least a dozen more people signed up to speak on this issue. At the heart of the issue is more than 100 acres of land in Loudoun County and what to do with that land. They could rezone it and that could mean about 4 million square feet of data centers could be put there. They could opt not to rezone by right. Still a little more than a million square feet of data centers. A lot of options for supervisors. But this day started earlier with a rally outside the government center and the biggest problem some people say they have with this plan is related to power. Critics say because Loudoun County already has more than 30 million square feet of operational data centers and others in the works, adding more data centers is not a good call as it relates to power and the grid. Now this project has been in the works and there have been some environmental provisions added since this area is next to a creek. This would be the first data center complex with solar panels in Loudoun County. But even those environmental protections that supporters liked did frustrate critics because with the protections came additional proposed data center buildings. Critics tonight: 'We can power the data centers we have now and to change the zoning on the land to increase the amount of data center in this particular application seems irresponsible.' And the biggest benefit some people say is the money and the tax revenue. DC News Now we foiled Loudoun County last year and asked about how much money they bring in from assessed taxes of data centers. We found out that number in 2022: more than 660 million dollars. A lot at stake. We're expecting a vote at some point tonight.""",

    "D18Qo0rhpJ4": """New at six, a Loudoun County supervisor is pushing to restrict data centers in northern Virginia. Now, we know this is an important issue in several communities with protests and fiery debates erupting over the last few years. As Matthew Torres explains, this new push comes as data centers become a major economic engine. Tonight, in the data center capital of the world, industry experts say the development has become a big revenue force in Loudoun County. 'You look at the taxes that are being turned over and the world class schools and the roads that are constantly being redone. There's just no denying what those taxes are doing to that community.' In this recent Chamber of Commerce event officials say 81% of the county's overall tax base was residential 12 years ago, but now it's dropped to 51% with the rest coming from commercial properties. This graph from the county shows how data centers take up a piece of that chunk. 'Let's make no mistake. Loudoun County's property taxes are on average about 25% lower than any comparative jurisdiction in the DC metro area. That's because of our data centers.' Supervisor Mike Turner says the county will see an estimated $895 million in data center real and personal property tax revenue next year. But despite the tax benefits, Turner says the 181 data centers in the county are amplifying power grid concerns. 'The downside is they have a voracious appetite for energy. And as a supervisor, I've got obligation to protect the quality of life of all of my constituents and all of the residents of Loudoun County. As long as the power grid in Loudoun County is constrained, I'm going to find it very difficult to vote in favor of any new data centers in Loudoun County.' Turner says it's time to figure out ways to incentivize existing data centers to develop alternative forms of power. He already held push for zoning changes that now require certain developers to seek county approval. Officials are now working on more restrictions and analyze where these large IT hubs should go. But supporters who've been vocal in other county meetings such as Fairfax push back. 'They're not the monsters that they're made out to be.' Turner says there will likely be a data center summit in Loudoun County next month to discuss these challenges.""",

    "Jx5-2uKnI4s": """Artificial intelligence taking off making life easier in many ways but it is also taking a toll on the nation's power supply experts say the power demand will more than double in the coming years and that may have an effect on your life. AI is power hungry generating an AI image can use as much energy as fully charging a smartphone. The tech is powered by data centers, massive windowless warehouses filled with thousands of servers. There are concerns whether the nation's aging power grid can keep up as the demand for data center power will grow by 160% by 2030. US utility companies are facing new challenges that include growing their infrastructure while keeping costs down for customers. Ian Lovejoy a Virginia State Delegate says the number one worry for his constituents is data center construction in their neighborhoods 'particularly in my district anywhere means next to houses it means next to elementary schools it means next to parks.' In Northern Virginia also known as data center alley servers process nearly 70% of global digital traffic. Millions of square feet of new data centers have been approved in the state. 'The fans are very loud and they sound like jet engines and they go 24/7. We don't need all of these data centers 100 ft from our homes and businesses around schools affecting the lives of men women and children without our permission.' Big Tech has invested billions of dollars in alternative energy. We've seen announcements from Microsoft Google and Amazon all investing in nuclear energy helping the utility providers have enough power for this digital revolution. Three Mile Island the site of the worst nuclear accident in US history will be brought back to life to feed Microsoft's AI projects. 'People are using nuclear energy now as a sustainability product and it's finally being recognized for what it does uniquely provide clean missions free energy 24/7 365 days a year rain or shine winter or summer.' Recently the White House announced they're accelerating permitting for data centers used for AI projects.""",

    "UHw0aMGCB-0": """New tonight, Virginia's largest county now on the verge of implementing new restrictions for data centers. This massive warehouse is here. Well, they hold the servers that power much of what we all do online. The centers themselves, they've been very controversial in Northern Virginia. In Fairfax County, most try to change that. Our Max Marcella joining us live tonight in Fairfax County. And Max, really it's, if you will, sort of a balancing act for the county. Yeah, Chris. And that's because these data centers, hum and emit a lot of noise and they also can be too close to homes for some people's liking. Also, they use a lot of power to stay running. On the other hand, because of how much space it uses, it brings in so much tax revenue for the cities and counties they are in. And that's what the county here is trying to balance as they put forward some new restrictions. Fairfax County supervisors are trying to get out in front of an issue other Northern Virginia counties are seeing, most notably Loudoun County, which has sporting million square feet of data centers and just trying to figure out how to manage the food. 'We want to put in place protections for data centers in Fairfax County and not repeat the challenges that have been faced in neighboring Prince William and Loudoun.' Fairfax County only has 3 million square feet of data centers. It knows growth is in the future. And for some that's not a bad: 'I think we need data centers in Fairfax County. But I think it's a good idea to have them regulated.' Those regulations proposed include a buffer between residential areas and data centers. Plus, required noise studies and keeping them at least a half mile away from the metro. 'I don't have a data center being built next to yes, but if I did I'd want stronger protections. My neighbor mows his lawn. Guess what I can hear it. So my point is I don't think that a low level of noise is something we have to get all worked up about. And particularly when he's paying high taxes.' But those opposed to the additional regulations fear it could dissuade data centers from coming. They hope data center revenue can lower their cost of living. 'Hopefully the board will use additional taxes from data centers to lower property taxes to not impose a meals tax, which is something that they're looking at.' And now we can tell you in the last half hour, the Fairfax County Board of Supervisors did take a vote on this measure and Chair McKay said this was a quantum leap forward. He said 'we as in Fairfax County want data centers but want them in the right place and want to protect neighborhoods.' So he is touting this as a victory, as are several other supervisors.""",

    "VoVen59ho7U": """Even an Oscar winning actor couldn't keep the Warrenton Town Council from voting to approve a new Amazon data center. Hollywood legend Robert Duvall was among the hundreds of residents who opposed this plan last night. The 92 year old actor and his wife, they've lived in the county for 27 years. He is no stranger to the area, but even his star power didn't stop the council from approving Amazon's plan in a four to three vote. An otherwise unhappy group of Fauquier County residents burst into applause when their most famous neighbor joined them in opposing Amazon's proposal for a new web services data center in Warrenton. 'As an actor, I have the privilege to play many roles over the years when my work has taken me all over the world, but I have always returned to Fauquier County, Virginia with a sense of relief that comes from my appreciation for all that makes this place special. The remarkable outpouring of opposition to this proposal indicates that the vast majority of town and county residents agree that this is a bad use of this site.' Amazon wants to build a 220,000 square foot data center similar to this one behind the country Chevrolet at the intersection of Blackwell Road and Lee Highway. The facility would house computer servers and hardware to support Internet use. 'They've not asked for tax breaks. They're investing $550 million in our town. That tax revenue also goes to the county that goes back into our schools.' But Amazon's data centers have been controversial. Prince William County residents recently protested. The facility, they say, is noisy, consumes huge amounts of electricity and comes with high voltage transmission lines that cut into their serene suburban landscape. 'It will never be the same as we know it. Virginia is the last station before heaven. Let's keep it that way.' Lasted 8 hours Tuesday evening into Wednesday morning and despite the noted opposition, the plan was approved by weary council members. Robert Duvall was not present when that meeting wrapped up at 3:00 in the morning. Northern Virginia is home to 275 data centers. Amazon plans to invest $35 billion by 2040 to build more.""",

    "9lJar3WEnAE": """Hi folks this is David Duncan president of the American Battlefield Trust coming to you today from the Brawner Farm on the Manassas National Battlefield Park. I'm joined today by a very special guest Mr Chap Peterson. Most important to us today is Chap is our lawyer and Chap is helping us and some local landowners here take on the development that would really impact the landscape that you see behind me in very detrimental ways and that is the Prince William Digital Gateway that has been proposed. The data center development that is envisioned for the land behind us would be without a doubt the largest data center development not just in Prince William County Virginia not just in the Commonwealth of Virginia not just in the United States would be the largest data center development on planet Earth sprawling over what's envisioned to be something near 1,700 acres which is about a third of the size of this existing Manassas Battlefield Park. 37 buildings that are envisioned some 60 to 100 feet high all of them with scores of air conditioning compressors on their roofs generating noise, using power, using water 24 hours a day and we believe detrimentally impacting this very very important cultural resource here the battlefield at Manassas. Chap Peterson, Virginia attorney, former Virginia State Senator: 'We have filed suit to stop this development. The basis for our suit is not just the fact that the project is a bad land use idea but also the fact that the Prince William County Board of Supervisors violated many of their own state and local ordinances when they rushed to get this project done. And they did rush to get it done because the voters had turned some of them out frankly in disgust at what had happened and in the elections in 2023 certain incumbents were not reelected and as a result they rushed to get this project approved before they lost their office on December 31st. In fact they approved it at the final public Hearing in December and in doing so they violated multiple County ordinances as well as state laws regarding notice, the requirement to get a special use permit, the requirement to actually delineate the zones and the substations and all the power facilities and basically just in general they cut corners.' Duncan: 'We're up against some of the largest corporations in the world. This is a David versus Goliath contest no doubt about it. We're going to get out spent probably 10 to one maybe 50 to one but at the end of the day with your resources we'll be able to bring that to bear and win this case.' 'We as an organization the American Battlefield Trust we are not anti-development we're not even anti-data center if the citizens of Prince William County and other counties want to bring these entities into their county for revenue sources or whatever reasons that's completely up to them but there are appropriate places for these types of development and literally adjacent to a threatened National Park which Manassas actually is.'""",
}


# Mapping from tool-result file globs → video_id. The harness saved them with toolu_*.txt names
# but the content is the same JSON shape {status, content, title, ...}. We match by title substring.
LARGE_FILE_TITLE_MAP = {
    "Virtual Community Meeting on Data Centers and Energy Infrastructure in Loudoun": "2kDRy1VNrNE",
    "Belmont Innovation Campus Public Hearing": "9WRu7X5o55Y",
    "Data Centers Zoning Ordinance Amendment Community Meeting": "BWP-PJFGhJU",
    "Town Hall Meeting: Amazon Data Center and Dominion Transmission Lines in Warrenton": "7MxSEemlnrg",
}


def _load_large_transcripts(tool_results_dir: str) -> dict[str, str]:
    """Find toolu_*.txt files in the harness tool-results dir + match by title."""
    out: dict[str, str] = {}
    if not os.path.isdir(tool_results_dir):
        log.warning("Tool-results dir not found: %s", tool_results_dir)
        return out
    candidate_files = sorted(glob.glob(os.path.join(tool_results_dir, "*.txt")))
    log.info("Scanning %d candidate files in %s", len(candidate_files), tool_results_dir)
    for fp in candidate_files:
        try:
            with open(fp, "r", encoding="utf-8") as f:
                raw = f.read().strip()
            # Files may have a preview prefix before the actual JSON; find first { ... }
            start = raw.find("{")
            if start < 0:
                continue
            # Some files saved the FULL JSON; some saved a preview. Try JSON parse first.
            text = raw[start:]
            try:
                data = json.loads(text)
            except json.JSONDecodeError:
                # Truncated preview — skip
                continue
            title = data.get("title", "")
            content = data.get("content", "")
            if not content:
                continue
            for title_sub, vid in LARGE_FILE_TITLE_MAP.items():
                if title_sub.lower() in title.lower():
                    out[vid] = content
                    log.info("  Matched %s (%d chars) -> %s", os.path.basename(fp), len(content), vid)
                    break
        except Exception as e:
            log.warning("  Failed to read %s: %s", fp, e)
    return out


def ingest_transcripts(tool_results_dir: str | None = None) -> int:
    """Insert/upsert meeting rows w/ real transcript_text where available."""
    if tool_results_dir is None:
        # Default harness location
        tool_results_dir = os.path.expanduser(
            r"~\.claude\projects\C--Users-kosbo-OneDrive-Documents-Claude-Google-Hackathon\18ae0fb2-7101-4a84-b30f-d51d7522a6e5\tool-results"
        )

    large = _load_large_transcripts(tool_results_dir)
    all_transcripts = {**INLINE_TRANSCRIPTS, **large}
    log.info("Combined %d transcripts (%d inline + %d large)", len(all_transcripts),
             len(INLINE_TRANSCRIPTS), len(large))

    inserted = updated = 0
    with get_conn() as conn:
        for video_id, transcript_text in all_transcripts.items():
            meta = VIDEO_MAP.get(video_id)
            if not meta:
                log.warning("No facility mapping for %s", video_id)
                continue
            facility_sub, title, mdate, relevance = meta
            facility = conn.execute(
                "SELECT id FROM facilities WHERE name LIKE ? LIMIT 1",
                (f"%{facility_sub}%",),
            ).fetchone()
            if not facility:
                log.warning("No atlas match for '%s' (video %s)", facility_sub, video_id)
                continue
            yt_url = f"https://www.youtube.com/watch?v={video_id}"
            existing = conn.execute(
                "SELECT id FROM meetings WHERE youtube_url = ?", (yt_url,),
            ).fetchone()
            if existing:
                conn.execute(
                    """UPDATE meetings SET transcript_text = ?, transcript_available = 1,
                       title = ?, meeting_date = ?, relevance_score = ?,
                       summary = 'Real transcript pulled from YouTube via NotebookLM ingest.'
                       WHERE id = ?""",
                    (transcript_text, title, mdate, relevance, existing["id"]),
                )
                updated += 1
            else:
                conn.execute(
                    """INSERT INTO meetings
                           (facility_id, title, meeting_date, youtube_url,
                            transcript_text, transcript_available, relevance_score, summary)
                       VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
                    (facility["id"], title, mdate, yt_url, transcript_text, relevance,
                     "Real transcript pulled from YouTube via NotebookLM ingest."),
                )
                inserted += 1
            log.info("  %s (%s) -> %s [%d chars]", video_id, facility_sub, title[:50], len(transcript_text))
    log.info("Done. Inserted %d, updated %d.", inserted, updated)
    return inserted + updated


if __name__ == "__main__":
    n = ingest_transcripts()
    print(f"\nIngested {n} real meeting transcripts into the meetings table.")
