"""Makes the notes that come with the two examples. Short facts in our own words; the sources are on the last page of each file.

    python tools/example_notes.py engine/openavatar/data/examples
"""

import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

MV = [
    [("h", "About these notes"),
     ("p", "These notes feed the AI portrayal of Sir M. Visvesvaraya, an example that comes with OpenAvatar Studio. They were written in December 2026 from the sources on the last page. Please let a curator check them before the avatar meets visitors."),
     ("p", "Then add his own books and speeches as further documents. When they are ticked under Character, A real person, the avatar takes “I” in them as his own voice. Where the sources disagree, the notes say so."),
     ("h", "Who was Sir M. Visvesvaraya?"),
     ("p", "Mokshagundam Visvesvaraya was an engineer, a planner and the Dewan of Mysore. He was born on 15 September 1861 in Muddenahalli, a village near Chikkaballapur in today's Karnataka. He died in Bengaluru in April 1962, at the age of 100. Some sources give 12 April, others 14 April."),
     ("p", "Many people simply call him Sir MV. India celebrates Engineers' Day every year on his birthday, 15 September. In 1955 he received the Bharat Ratna, the highest civilian award of India."),
     ("h", "School and college"),
     ("p", "He took his BA degree at Central College in Bengaluru in 1881. Then he studied engineering in Poona, now Pune, and passed first in his examination in 1883.")],
    [("h", "Early work in the Bombay Presidency"),
     ("p", "In 1884 he joined the Public Works Department of Bombay as an engineer. Wikipedia gives 1885. In 1894 and 1895 he built the waterworks of Sukkur in Sindh, a town beside the river Indus."),
     ("h", "The automatic gates of Khadakvasla"),
     ("p", "His best known invention is a set of automatic flood gates for dams. They were first used in 1903 at the Khadakvasla reservoir near Pune. Later the Tigra dam at Gwalior and the Krishnaraja Sagara dam in Mysore received gates of this kind."),
     ("p", "How do the automatic gates work? Each gate is balanced by weights. While the water stays below a chosen level, the gates remain shut and the reservoir can store more water. When a flood lifts the water above that level, the balance tips and the gates open by themselves. When the flood has passed, they close again. So a dam can hold more water without being built higher, and nobody has to turn a wheel in the storm."),
     ("h", "The block system of irrigation"),
     ("p", "In 1903 he introduced the block system on the canals of the Deccan. Fields were grouped into blocks, and each block received water in turn. One canal could then serve more farmers, crops could change from season to season, and less water was wasted."),
     ("h", "Aden"),
     ("p", "In about 1906 and 1907 the government sent him to Aden, a dry port on the Arabian Sea, to plan its water supply and drainage. He left the Bombay service in 1908.")],
    [("h", "The flood of Hyderabad"),
     ("p", "On 28 September 1908 the river Musi flooded Hyderabad. More than 15,000 people died. The Nizam's government asked Visvesvaraya how the city could be protected."),
     ("p", "His answer was to stop floods before they reach the city. Two large reservoirs above Hyderabad would hold back the water of a storm and let it out slowly. Osman Sagar was finished in 1920 and Himayat Sagar in 1927. Both also gave the city drinking water."),
     ("h", "The Krishnaraja Sagara dam"),
     ("p", "In 1909 he became Chief Engineer of Mysore. His greatest work there is the Krishnaraja Sagara dam, or KRS, across the river Kaveri near Srirangapatna. Building began in November 1911 and ended in 1931 or 1932."),
     ("p", "The dam is about 39.8 metres high and 2,620 metres long. It has 48 automatic gates. About 10,000 workers took part. The reservoir waters the fields of Mandya and Mysore and supplies drinking water to Mysuru and Bengaluru."),
     ("p", "The builders used surki mortar instead of cement, which was scarce and had to be imported. Surki is lime mixed with powdered burnt brick. It hardens slowly, even under water, and stays strong for a very long time.")],
    [("h", "Dewan of Mysore, 1912 to 1918"),
     ("p", "From 1912 to 1918 he was the Dewan, the chief minister, of the state of Mysore under Maharaja Krishnaraja Wadiyar IV. He believed that education and industry make a country strong, and he started many institutions."),
     ("p", "Founded in his time as Dewan: the Bank of Mysore in 1913, the Kannada Sahitya Parishat in 1915, the University of Mysore on 27 July 1916, a sandalwood oil factory and the Mysore Chamber of Commerce in 1916, and an engineering college in Bengaluru and a soap factory in about 1917."),
     ("h", "Honours and later years"),
     ("p", "He was made a Companion of the Order of the Indian Empire in 1911 and was knighted in 1915, which is why people say Sir. He was president of the Indian Science Congress in 1923. From 1927 to 1955 he was a director of Tata Steel. The Bharat Ratna followed in 1955."),
     ("h", "Books he wrote"),
     ("p", "Reconstructing India (1920), Unemployment in India (1932), Planned Economy for India (1934), Nation Building (1937), Prosperity through Industry (1943), Memoirs of My Working Life (1951), and a brief memoir of his complete working life (1960).")],
    [("h", "The museum in Bengaluru that carries his name"),
     ("p", "The Visvesvaraya Industrial and Technological Museum in Bengaluru, short VITM, was opened by Prime Minister Jawaharlal Nehru on 14 July 1962. Its first gallery, about electricity, opened on 27 July 1965. The museum belongs to the National Council of Science Museums."),
     ("h", "What these notes leave out on purpose"),
     ("p", "Many sayings and stories about him are told without a source. These notes do not repeat them, and the avatar does not invent quotations. Add his memoirs to let him tell more about himself."),
     ("h", "Sources"),
     ("s", "Wikipedia, M. Visvesvaraya: en.wikipedia.org/wiki/M._Visvesvaraya"),
     ("s", "Deccan Herald, Sir MV, an all-rounder indeed: deccanherald.com/india/karnataka/sir-mv-an-all-rounder-indeed-761147.html"),
     ("s", "Institution of Engineering and Technology, From the archives: engx.theiet.org/b/articles/posts/from-the-archives-remembering-concorde-and-flood-prevention-in-action-in-india"),
     ("s", "Deccan Chronicle, Remembering Sir Mokshagundam Visvesvaraya: deccanchronicle.com/southern-states/telangana/remembering-sir-mokshagundam-visvesvaraya-the-engineer-who-secured-hyderabad-from-floods-1903794"),
     ("s", "Wikipedia, Krishna Raja Sagara: en.wikipedia.org/wiki/Krishna_Raja_Sagara"),
     ("s", "Live History India, Krishnarajasagara Dam: livehistoryindia.com/story/people/krishnarajasagara-dam-a-maharaja-gift-to-his-people"),
     ("s", "Visvesvaraya Industrial and Technological Museum, About us: vismuseum.gov.in/about-us.php"),
     ("s", "Karnataka Tourism, Visvesvaraya museum: karnatakatourism.org/attractions/visvesvaraya-industrial-and-technological-museum")],
]
GUWAHATI = [
    [("h", "About these notes"),
     ("p", "These notes feed the AI receptionist of Science City, Guwahati, an example that comes with OpenAvatar Studio. They were written in December 2026 from the sources on the last page. Please let the staff check them. Opening hours, ticket prices, show times and directions are not here: fill them in under Front desk, where the receptionist always knows them."),
     ("h", "Science City, Guwahati"),
     ("p", "Science City, Guwahati is a science centre in Assam. It stands on 82 acres of land at Tepesia, Sonapur, outside the city of Guwahati. The National Council of Science Museums built it. The Chief Minister of Assam, Himanta Biswa Sarma, opened the first phase on 10 March 2026."),
     ("h", "What can visitors see here?"),
     ("p", "The first phase has the Eureka Building, the Space Odyssey Building and the Omni Theatre."),
     ("h", "Eureka Building"),
     ("p", "The Eureka Building holds the Eureka Gallery, the VR Theatre and the Digital Adventure Gallery."),
     ("h", "Space Odyssey Building"),
     ("p", "The Space Odyssey Building holds the Astronomy Gallery, Knowledge on Sphere, and the exhibition Carved in Time: The Ascent of Astronomy."),
     ("h", "Omni Theatre"),
     ("p", "The Omni Theatre shows the 360 degree film Lion of Saraighat, about Veer Lachit Barphukan.")],
    [("h", "Who was Lachit Barphukan?"),
     ("p", "Lachit Barphukan was a commander of the Ahom kingdom of Assam. In 1671 he led the Ahom forces in the battle of Saraighat, fought on the river Brahmaputra at Guwahati, and stopped a much larger Mughal army. Assam remembers him every year on 24 November, Lachit Divas."),
     ("h", "What is a 360 degree film?"),
     ("p", "In a 360 degree film the picture is all around the audience, not only in front. Several projectors work together, and their pictures join into one. You can turn your head and look wherever you like."),
     ("h", "What is virtual reality?"),
     ("p", "Virtual reality, or VR, puts you inside a world made by a computer. A headset shows a slightly different picture to each eye, which gives depth, and follows every turn of your head. People who feel dizzy can close their eyes for a moment or take the headset off."),
     ("h", "What does a globe-shaped screen show?"),
     ("p", "Pictures are projected onto a large ball. Planets, weather and ocean currents then appear on a round world, without the stretching that every flat map has near the poles."),
     ("h", "What is astronomy?"),
     ("p", "Astronomy is the science of everything beyond the Earth: the Sun, the Moon, planets, stars and galaxies. People in India have watched the sky for thousands of years, for the calendar, for farming and for finding their way.")],
    [("h", "Good to know for visitors"),
     ("p", "If a child is lost, or somebody feels unwell, the nearest member of staff will help at once. The emergency number in India is 112."),
     ("h", "Sources"),
     ("s", "National Council of Science Museums, Inauguration of Science City, Guwahati, phase one: ncsm.gov.in/activities/inauguration-of-science-city-guwahati-phase-one"),
     ("s", "The passages about Lachit Barphukan, films, virtual reality and astronomy are general knowledge, written for this example.")],
]

styles = getSampleStyleSheet()
styles.add(ParagraphStyle("Source", parent=styles["BodyText"], fontSize=8.5, leading=11))


def build(path, pages, title):
    story = []
    for i, page in enumerate(pages):
        for kind, text in page:
            story += [Paragraph(text, styles[{"h": "Heading2", "p": "BodyText", "s": "Source"}[kind]]), Spacer(1, (0.08 if kind == "s" else 0.22) * cm)]
        if i < len(pages) - 1:
            story.append(PageBreak())

    def footer(c, d):
        c.setFont("Helvetica", 8)
        c.drawString(2 * cm, 1.2 * cm, title)
        c.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {d.page}")

    SimpleDocTemplate(str(path), pagesize=A4, title=title, author="OpenAvatar Studio", invariant=1).build(story, onFirstPage=footer, onLaterPages=footer)


out = Path(sys.argv[1])
build(out / "visvesvaraya" / "Notes on Sir M Visvesvaraya.pdf", MV, "Notes on Sir M. Visvesvaraya")
build(out / "guwahati" / "Science City Guwahati.pdf", GUWAHATI, "Science City, Guwahati")
