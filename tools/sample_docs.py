"""Makes the sample guide that ships with the app. The museum in it is invented, so nothing here can be mistaken for a fact."""

import sys

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

PAGES = [
    [("h", "Welcome to the Nandi Hall of Machines"),
     ("p", "This sample guide describes an invented museum, so that you can try OpenAvatar Studio before adding your own documents. Nothing in it is real."),
     ("h", "Opening hours and tickets"),
     ("p", "The Nandi Hall of Machines is open from 9:30 am to 6:00 pm, Tuesday to Sunday. It is closed on Mondays. Adult tickets cost Rs 75 and school groups pay Rs 25 for each student. The ticket counter closes at 5:15 pm."),
     ("p", "Lockers are beside the main entrance. The canteen on the ground floor serves lunch from 12:30 pm to 3 pm. Wheelchairs are free of charge at the help desk.")],
    [("h", "The Harrowgate steam engine"),
     ("p", "The largest machine in the hall is the Harrowgate steam engine. It was built in 1907 and drove the looms of a cotton mill until 1971. The engine weighs 38 tonnes and its flywheel is 5.2 metres across."),
     ("p", "Coal heated water in the boiler to make steam. The steam pushed a piston back and forth inside the cylinder. A connecting rod and a crank turned that movement into the turning of the flywheel, and belts carried the power to the looms."),
     ("p", "The engine runs for visitors every day at 11:30 am and 3:30 pm. For safety it now runs on compressed air, not on steam.")],
    [("h", "The Vayu glider"),
     ("p", "The Vayu glider hangs above the staircase. Engineer Lalitha Shenvi designed it in 1938. It has a wingspan of 11 metres, a frame of spruce wood, and no engine at all."),
     ("p", "A glider flies because air moving over the curved wing pushes it upward. This push is called lift. Shenvi's longest flight lasted 42 minutes, along the ridge of the Nandi hills."),
     ("h", "The Kaveri water wheel"),
     ("p", "The Kaveri water wheel stands in the garden. Falling water fills its 24 buckets and their weight turns the wheel. It lit 60 electric lamps in the village of Hosahalli in 1922.")],
    [("h", "For schools"),
     ("p", "Teachers can book the Lever Lab, a 45-minute workshop for classes 5 to 8, where students lift their own teacher with a long lever. Groups are limited to 40 students."),
     ("p", "Photography is allowed everywhere without flash. Drones and tripods need permission from the office.")],
]

styles = getSampleStyleSheet()
story = []
for i, page in enumerate(PAGES):
    for kind, text in page:
        story += [Paragraph(text, styles["Heading2" if kind == "h" else "BodyText"]), Spacer(1, 0.25 * cm)]
    if i < len(PAGES) - 1:
        story.append(PageBreak())


def footer(c, d):
    c.setFont("Helvetica", 8)
    c.drawString(2 * cm, 1.2 * cm, "Nandi Hall of Machines: visitor guide (sample, invented)")
    c.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {d.page}")


SimpleDocTemplate(sys.argv[1], pagesize=A4, title="Sample visitor guide", author="OpenAvatar Studio").build(story, onFirstPage=footer, onLaterPages=footer)
