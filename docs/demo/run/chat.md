# Chat and reviews

## Messages

**user:** Tai xay nen tang giup sinh vien dai hoc tim co van nghe nghiep.

**intent_router:** Got your idea for a platform that helps university students find career counselling; I will start by planning who to interview.

**planner:** I have three questions about who the students are, who the advisers are, and how the platform is paid for, because each answer changes whom we interview and what we ask them. The interview plan is written next, once you have answered or accepted my proposals.

**planner:** The plan interviews university students, professional career advisers, university career staff, university administrators and employers, and asks how career advice works today, how students and advisers would be matched, what data people will share, and who would pay. The idea still leaves open the country, the size of the first group, the advice channels and any systems to connect to, so the plan treats these as gaps to close in the interviews. The payment model is not decided, so the interviews ask who values the platform and who would pay.

**corpus_builder:** I kept three documents that carry real stakeholder voices. Two are student surveys: one shows where students actually turn for career advice and how few use their career centre, the other shows how many students feel unprepared for the job market. The third is a study of academic advisers that measures how caseload size limits the individual support they can give. The corpus has no employer or university administrator voice, so the questions about who pays and who approves a platform have no source here, and the professional career adviser voice is weak.

**stakeholder_miner:** - **Ghi nho co van DH Bach Khoa**: The document is a short set of mentoring notes, and it does hold stakeholder voice: it records what parents, students and advisers want. Parents want a searchable list of frequently asked questions because most mentoring questions repeat every week, students want to find an adviser by career field and free time and to book in a few taps, and advisers want to filter requests before accepting them and to have a clear schedule without overlaps.
- **Nearly Half of College Students Don’t Feel Career-Ready, Forage Study Finds**: This is a survey report about how college students research careers and how ready they feel. It holds the students' voice only as measured answers, not as their own words: they turn to family, social media and YouTube far more than to career centers, and nearly half are not confident about getting a job after college.
- **Early Careers Survey 2021: Careers advice and guidance | Luminate**: This is a survey report, and it holds no direct stakeholder voice: it reports measured behaviour of school pupils and college or sixth form students rather than their own words. What it records is where these students looked for careers advice and which sources they found most helpful, with the internet and family used most and careers professionals used by under a third.
- **Denise L. Seyl**: This is a study abstract, and it does carry the voice of academic advisers, though only as the authors summarize what the advisers reported. The advisers care most about how many students they carry: large caseloads and added duties stop them from building strong connections and giving individualized support, and they see 150 to 250 students as the workable range depending on how complex the program is.

**persona_generator:** I built five interviewees from the evidence: three students and two advisers. The students differ in how they look for advice today and how much they trust it, and the advisers differ in how much of their day is taken by caseload and scheduling. No document speaks for university administrators or for employers, so those two types of the plan have no interviewee, and the parents mentioned in the university notes are not one of the plan's types.

**interviewer:** Linh's interview shows a clear picture of how she looks for advice and what stops her: she searches for an adviser in her field during a gap between lectures, and when the booking page kept spinning for about a minute she closed it and asked a classmate instead. She looks for advice only a few times a term, in bursts, and mostly relies on classmates or her own searches. The interview ended at the turn limit, so the topics about matching, trust and privacy, payment and barriers were not covered with her.

**interviewer:** Minh is a final-year student who is unsure what employers want on a CV. For his last question he asked his older cousin, then watched YouTube videos, and he did not think of the career center at all. He would rather ask someone who knows his field, such as a professor, but only one he already knows.

**interviewer:** An is a first-years student who turns to the internet and then her family when she has a careers question, and she says the online advice is too general for her situation. The one careers adviser she saw listened to her properly, and she rates that advice highest, but she does not know how to find an adviser again, so her questions drift for weeks until college brings up the next one. She has no fixed plan yet and relies on free sources, so the gap for her is knowing where to reach a professional.

**interviewer:** Hoa reads each mentoring request before she accepts it, because she wants to know whether she is the right adviser for that student. When a request is too thin, she asks the student what they study and what they need before she agrees to a time, and she checks her own calendar so that she never has two meetings at once. The interview stopped at the turn limit, so several topics are still open, including what she cannot do today because of time or rules, what she would need to trust a platform, and who should pay for career advice.

**interviewer:** Tuan's caseload is well past the 150 to 250 students the study called ideal, and in a typical week he only meets a handful of them in short slots. The rest get a brief message or a pointer to general resources, and he admits he does not follow up, so students like the one unsure about switching programs are left to come back on their own. He would welcome anything that cuts routine questions so he can spend his time on the students who need him most.

**analyst:** I read the interviews of the five personas and turned them into 14 raw requirements, 12 analyzed requirements, 3 latent needs, 4 assumptions, 5 ambiguity issues and 2 conflicts. The two that matter most are the open conflict between students who want to book a free slot in a few clicks and the adviser who wants to read and accept every request first, and the fact that students do not know where to find a careers adviser at all.

**requirement_engineer:** The specification holds 14 requirements: 11 functional, 2 non-functional and 1 constraint, each with a measurable acceptance criterion and a trace back to the analysis. Two limits have no number in the sources and are put to you in the review: how many steps and how long a booking may take, and how long a held slot stays reserved. The two high-severity conflicts are settled in the requirements, and the choices are named in the review.

**backlog_manager:** The backlog holds 16 epics and 24 user stories, one story or more for each of the 16 requirements, ordered so that a student can find an adviser and book before the adviser-side work that depends on it. It leaves out sign-in, adviser accounts and cancelling a request, because the specification does not ask for them.

**validator:** The documents do not pass yet. The requirement that advisers record their free slots in the platform is marked as an inspection item, so no story has to build it, and every slot list in the backlog depends on it. The three open questions are also still unanswered, and two of them decide what the adviser search and the adviser's field actually mean.

**requirement_engineer:** The specification now holds 18 requirements, and the one that advisers record their free slots is a working feature checked by a test rather than by inspection. Two terms that builders could not act on are now defined: career field is the industry an adviser works in, and field of study is the subject a student studies. One decision is still yours: whether an adviser's field is the industry the adviser works in or the subject the adviser advises on, because the search and the display both rest on it.

**backlog_manager:** The backlog now has a story for every requirement, including the adviser's availability, which had only an epic before. The open questions about the adviser's field, the right fit and the booking speed are written into the stories they affect, and career field, field of study and general resource are each given a clear meaning. What is still open is the user's answer on those three questions; the stories build on the assumptions the specification already states.

**validator:** The documents do not pass yet. One problem blocks the build: the open question about what makes an adviser the right fit is still unanswered, and the accept-or-decline requirement rests on it. There are also smaller problems: the one-day hold and the one-minute booking time are assumptions that the open question about booking speed has not settled, and a few stories do not cover every acceptance criterion of their requirement.

## Reviews

### checkpoint_plan

```json
{
  "questions": [
    {
      "key": "student_scope",
      "type": "single_select",
      "prompt": "Which students should the platform serve first?",
      "required": false,
      "choices": [
        {
          "key": "all_students",
          "label": "All university students",
          "requires_text": false,
          "description": "Students of every year and field can look for an adviser, and the interviews cover a mix of them."
        },
        {
          "key": "final_year",
          "label": "Final-year students only",
          "requires_text": false,
          "description": "The platform starts with students who are about to graduate and are choosing a career, and the interviews focus on them."
        },
        {
          "key": "one_field",
          "label": "Students of one field",
          "requires_text": false,
          "description": "The platform starts with a single field of study, and the interviews stay inside that field."
        },
        {
          "key": "other",
          "label": "Something else, please tell me",
          "requires_text": true
        }
      ],
      "min_selected": null,
      "max_selected": null,
      "default_answer": {
        "choice_keys": [
          "all_students"
        ],
        "text": null,
        "number": null
      },
      "source": "agent"
    },
    {
      "key": "adviser_source",
      "type": "single_select",
      "prompt": "Who should act as the career advisers on the platform?",
      "required": false,
      "choices": [
        {
          "key": "industry_professionals",
          "label": "Working professionals from companies",
          "requires_text": false,
          "description": "People in jobs give advice in their spare time, so the interviews include employers and working professionals."
        },
        {
          "key": "university_staff",
          "label": "University career staff and lecturers",
          "requires_text": false,
          "description": "The university's own career centre and teaching staff advise the students, so the interviews stay inside the university."
        },
        {
          "key": "both",
          "label": "Both professionals and university staff",
          "requires_text": false,
          "description": "The platform mixes outside professionals with the university's own staff, and the interviews cover both groups."
        },
        {
          "key": "other",
          "label": "Something else, please tell me",
          "requires_text": true
        }
      ],
      "min_selected": null,
      "max_selected": null,
      "default_answer": {
        "choice_keys": [
          "both"
        ],
        "text": null,
        "number": null
      },
      "source": "agent"
    },
    {
      "key": "funding_model",
      "type": "single_select",
      "prompt": "How is the platform meant to be paid for?",
      "required": false,
      "choices": [
        {
          "key": "university_funded",
          "label": "Paid for by the university",
          "requires_text": false,
          "description": "The university pays and students use it for free, so the interviews include the people who hold the budget."
        },
        {
          "key": "student_pays",
          "label": "Students pay a fee",
          "requires_text": false,
          "description": "Students pay for advice, so the interviews ask what they would pay for and how much."
        },
        {
          "key": "not_decided",
          "label": "Not decided yet",
          "requires_text": false,
          "description": "The plan treats the funding as open and the interviews ask who would pay."
        },
        {
          "key": "other",
          "label": "Something else, please tell me",
          "requires_text": true
        }
      ],
      "min_selected": null,
      "max_selected": null,
      "default_answer": {
        "choice_keys": [
          "not_decided"
        ],
        "text": null,
        "number": null
      },
      "source": "agent"
    }
  ],
  "option": null,
  "feedback": null,
  "answers": {
    "student_scope": {
      "choice_keys": [
        "all_students"
      ],
      "text": null,
      "number": null
    },
    "adviser_source": {
      "choice_keys": [
        "both"
      ],
      "text": null,
      "number": null
    },
    "funding_model": {
      "choice_keys": [
        "not_decided"
      ],
      "text": null,
      "number": null
    }
  }
}
```

### checkpoint_personas

```json
{
  "questions": [],
  "option": "approve",
  "feedback": null,
  "answers": {}
}
```

### checkpoint_analysis

```json
{
  "questions": [],
  "option": "accept",
  "feedback": null,
  "answers": {}
}
```

### checkpoint_spec

```json
{
  "questions": [],
  "option": "ok",
  "feedback": null,
  "answers": {}
}
```

### checkpoint_spec

```json
{
  "questions": [],
  "option": "ok",
  "feedback": null,
  "answers": {}
}
```
