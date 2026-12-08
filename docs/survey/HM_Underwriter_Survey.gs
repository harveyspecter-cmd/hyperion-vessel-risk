/**
 * HYPERION market survey for hull and machinery (H&M) underwriters.
 * How to use: go to https://script.google.com, New project, paste this whole file, Save, then Run "createSurvey".
 * Approve the permission prompt (it creates one Google Form in your Drive). The form links appear in
 * View > Logs (Execution log). Responses can be linked to a Google Sheet from the form's Responses tab.
 */
function createSurvey() {
  var form = FormApp.create('Vessel Risk Intelligence for Hull and Machinery Underwriting: Research Survey');
  form.setDescription(
    'I am a student in the Blended Post Graduate Programme at IIM Ahmedabad, researching how vessel risk ' +
    'information could support hull and machinery underwriting in India. The survey takes about 10 minutes.\n\n' +
    'The results quoted in this survey come from my academic research on public data. They are research ' +
    'findings, not a validated commercial product, and they measure public proxies (sanctions designations and ' +
    'port state control detentions), not insured losses.\n\n' +
    'Your answers are used for academic research only. Nothing is published with your name or organisation ' +
    'unless you give permission in the last section. You may skip any question that is not marked required.');
  form.setProgressBar(true);
  form.setCollectEmail(false);
  form.setAllowResponseEdits(false);
  form.setConfirmationMessage('Thank you. Your answers will directly shape this research.');

  // ---------- Section 1: About you ----------
  form.addSectionHeaderItem().setTitle('1. About you and your book');
  form.addMultipleChoiceItem().setTitle('Which best describes your organisation?')
      .setChoiceValues(['Public sector general insurer', 'Private general insurer', 'Reinsurer',
                        'Broker', 'P&I club or mutual', 'Marine surveyor or loss adjuster'])
      .showOtherOption(true).setRequired(true);
  form.addMultipleChoiceItem().setTitle('Your role')
      .setChoiceValues(['Underwriter', 'Senior or chief underwriter', 'Head of marine or hull department',
                        'Claims', 'Risk or compliance'])
      .showOtherOption(true).setRequired(true);
  form.addMultipleChoiceItem().setTitle('Years of marine insurance experience')
      .setChoiceValues(['Under 3', '3 to 7', '8 to 15', 'Over 15']).setRequired(true);
  form.addCheckboxItem().setTitle('Which lines do you write or handle?')
      .setChoiceValues(['Hull and machinery', 'Hull war', 'P&I', 'Cargo', 'Loss of hire',
                        'Bharat Maritime Insurance Pool business']).showOtherOption(true);
  form.addMultipleChoiceItem().setTitle('About how many vessels or hull risks do you or your team assess in a year?')
      .setChoiceValues(['Under 50', '50 to 200', '200 to 500', '500 to 1,000', 'Over 1,000']);

  // ---------- Section 2: Current workflow ----------
  form.addPageBreakItem().setTitle('2. How you assess a vessel today');
  form.addCheckboxItem().setTitle('Which sources do you use when assessing a hull risk?')
      .setChoiceValues(['Equasis', 'Classification society records', 'Port state control inspection history',
                        'Pre-risk or condition survey', 'Broker submission and owner information',
                        'S&P Sea-web, Lloyd\'s List Intelligence or similar paid database',
                        'Windward, Pole Star, Kpler or similar risk platform',
                        'AIS tracking (MarineTraffic, VesselFinder or similar)', 'Sanctions screening tool',
                        'Internal claims history']).showOtherOption(true).setRequired(true);
  form.addMultipleChoiceItem().setTitle('How long does a typical new hull risk assessment take you?')
      .setChoiceValues(['Under 30 minutes', '30 minutes to 2 hours', 'Half a day', 'One day or more']);
  form.addScaleItem().setTitle('How confident are you that you know a vessel\'s recent operating behaviour ' +
      '(where it went, what it did) when you quote?')
      .setBounds(1, 5).setLabels('Not confident', 'Very confident');
  form.addGridItem().setTitle('How much of a problem is each of these in your hull underwriting?')
      .setRows(['Incomplete information on vessel condition', 'Owner or manager quality hard to judge',
                'Recent detentions or deficiencies found too late', 'Sanctions or dark fleet exposure',
                'Flag or ownership changes not visible', 'Too much manual research per risk',
                'Pricing pressure leaves no time for deeper checks'])
      .setColumns(['Not a problem', 'Minor', 'Moderate', 'Serious', 'Critical']);
  form.addParagraphTextItem().setTitle('Describe a recent case where better vessel information would have ' +
      'changed your decision (no names needed).');

  // ---------- Section 3: Value of specific signals ----------
  form.addPageBreakItem().setTitle('3. Which signals matter for hull and machinery');
  form.addGridItem().setTitle('How useful would each signal be for a hull and machinery decision?')
      .setRows(['Risk of port state detention in the next 6 months', 'Past detentions across all regions',
                'Risk of sanctions designation in the next 12 months', 'Calls at sanctioned or high-risk ports',
                'Flag, name or ownership changes', 'AIS gaps (transponder off)',
                'Loitering or ship-to-ship transfer areas', 'Vessel age and build era',
                'Company or manager detention record'])
      .setColumns(['Not useful', 'Slightly', 'Useful', 'Very useful', 'Essential']);
  form.addCheckboxItem().setTitle('If a vessel scored as high risk, what would you do?')
      .setChoiceValues(['Ask for a condition survey', 'Load the premium', 'Raise the deductible',
                        'Add warranties or conditions', 'Refer to a senior underwriter', 'Decline',
                        'Nothing; it would not change my decision']).showOtherOption(true);

  // ---------- Section 4: Research results ----------
  form.addPageBreakItem().setTitle('4. Reaction to the research results')
      .setHelpText('Two models were tested on ships and time periods they had never seen. ' +
      'Sanctions model: among merchant ships in 12 sea areas, it flagged about 15 percent of ships and those ' +
      'flags included about 90 percent of the ships later designated by the UK or EU within 12 months ' +
      '(ROC AUC 0.95 on untouched data). Detention model: ranks the risk of a port state detention within ' +
      '6 months (ROC AUC about 0.79 on development data, not yet confirmed on untouched data). Both use free ' +
      'public data: AIS behaviour, sanctions lists and port state control detention lists.');
  form.addScaleItem().setTitle('How useful would the detention-risk ranking be for hull and machinery?')
      .setBounds(1, 5).setLabels('Not useful', 'Very useful').setRequired(true);
  form.addScaleItem().setTitle('How useful would the sanctions-risk ranking be for your wider marine book?')
      .setBounds(1, 5).setLabels('Not useful', 'Very useful').setRequired(true);
  form.addMultipleChoiceItem().setTitle('Compared with the tools you use now, this would be')
      .setChoiceValues(['Mostly new information', 'Partly new', 'Mostly what I already have',
                        'Not sure; I would need to see it']).setRequired(true);
  form.addCheckboxItem().setTitle('What would you need before trusting such a score?')
      .setChoiceValues(['The reasons behind each score, in plain words', 'A track record on past cases',
                        'Validation on our own portfolio or claims', 'Independent or regulatory acceptance',
                        'Known data sources and update dates', 'A named team accountable for it'])
      .showOtherOption(true);

  // ---------- Section 5: Format and willingness to pay ----------
  form.addPageBreakItem().setTitle('5. Format and price');
  form.addCheckboxItem().setTitle('Preferred way to receive it')
      .setChoiceValues(['One-page vessel report (PDF) per risk', 'Web dashboard', 'Excel batch for a fleet',
                        'API into our underwriting system', 'Monthly alert on vessels in our book'])
      .showOtherOption(true);
  form.addMultipleChoiceItem().setTitle('What would your organisation reasonably pay per vessel report?')
      .setChoiceValues(['Would not pay', 'Under Rs 1,000', 'Rs 1,000 to 2,500', 'Rs 2,500 to 5,000',
                        'Rs 5,000 to 10,000', 'Over Rs 10,000']).setRequired(true);
  form.addMultipleChoiceItem().setTitle('What would your organisation reasonably pay for a monthly subscription ' +
      'covering your hull book?')
      .setChoiceValues(['Would not pay', 'Under Rs 50,000', 'Rs 50,000 to 1 lakh', 'Rs 1 to 2.5 lakh',
                        'Rs 2.5 to 5 lakh', 'Over Rs 5 lakh']).setRequired(true);
  form.addMultipleChoiceItem().setTitle('Which commercial model would be easiest to approve?')
      .setChoiceValues(['Free pilot, then per-report fee', 'Per-report fee from the start',
                        'Annual subscription', 'Bundled into a broker or reinsurer service',
                        'Paid by the Bharat Maritime Insurance Pool or an industry body'])
      .showOtherOption(true);
  form.addParagraphTextItem().setTitle('Who would need to approve a paid pilot, and how long would that take?');
  form.addParagraphTextItem().setTitle('What would make this clearly worth paying for, compared with what you use now?');

  // ---------- Section 6: Follow-up and consent ----------
  form.addPageBreakItem().setTitle('6. Follow-up and consent');
  form.addMultipleChoiceItem().setTitle('Would you test a free sample vessel report on 5 to 10 vessels of your choice?')
      .setChoiceValues(['Yes', 'Maybe', 'No']).setRequired(true);
  form.addMultipleChoiceItem().setTitle('How may I use your answers?')
      .setChoiceValues(['Anonymous and aggregated only',
                        'Quote me anonymously (role and organisation type only)',
                        'Quote me by name and organisation in my academic report'])
      .setRequired(true);
  form.addTextItem().setTitle('Name (optional)');
  form.addTextItem().setTitle('Organisation (optional)');
  form.addTextItem().setTitle('Email or phone for the sample report (optional)');

  Logger.log('Share this link with respondents: ' + form.getPublishedUrl());
  Logger.log('Edit the form here: ' + form.getEditUrl());
}
