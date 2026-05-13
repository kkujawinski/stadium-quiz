const DATA_URL = "./data/stadium_images_catalog.csv";
const OPTION_COUNT = 4;

const state = {
  allQuestions: [],
  quizQuestions: [],
  results: [],
  currentIndex: 0,
  score: 0,
  answered: false,
};

const els = {
  datasetSummary: document.getElementById("dataset-summary"),
  leagueOptions: document.getElementById("league-options"),
  questionCount: document.getElementById("question-count"),
  questionHelp: document.getElementById("question-help"),
  startButton: document.getElementById("start-button"),
  resetButton: document.getElementById("reset-button"),
  statusMessage: document.getElementById("status-message"),
  emptyState: document.getElementById("empty-state"),
  quizStage: document.getElementById("quiz-stage"),
  summaryStage: document.getElementById("summary-stage"),
  progressLabel: document.getElementById("progress-label"),
  scoreLabel: document.getElementById("score-label"),
  stadiumImage: document.getElementById("stadium-image"),
  missingImage: document.getElementById("missing-image"),
  leagueLabel: document.getElementById("league-label"),
  answerOptions: document.getElementById("answer-options"),
  answerFeedback: document.getElementById("answer-feedback"),
  nextButton: document.getElementById("next-button"),
  summaryBox: document.getElementById("summary-box"),
  resultsList: document.getElementById("results-list"),
  playAgainButton: document.getElementById("play-again-button"),
};

function parseCsv(text) {
  const rows = [];
  let current = "";
  let row = [];
  let inQuotes = false;

  for (let i = 0; i < text.length; i += 1) {
    const char = text[i];
    const next = text[i + 1];

    if (char === '"') {
      if (inQuotes && next === '"') {
        current += '"';
        i += 1;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (char === "," && !inQuotes) {
      row.push(current);
      current = "";
    } else if ((char === "\n" || char === "\r") && !inQuotes) {
      if (char === "\r" && next === "\n") {
        i += 1;
      }
      row.push(current);
      current = "";
      if (row.some((value) => value !== "")) {
        rows.push(row);
      }
      row = [];
    } else {
      current += char;
    }
  }

  if (current !== "" || row.length > 0) {
    row.push(current);
    if (row.some((value) => value !== "")) {
      rows.push(row);
    }
  }

  if (rows.length === 0) {
    return [];
  }

  const [header, ...dataRows] = rows;
  return dataRows.map((values) => {
    const item = {};
    header.forEach((key, index) => {
      item[key] = values[index] ?? "";
    });
    return item;
  });
}

function normalizeQuestions(rows) {
  return rows
    .filter((row) => row.local_path && row.location && row.stadium)
    .map((row, index) => ({
      id: `${row.local_path}-${index}`,
      league: row.league.trim(),
      team: row.team.trim(),
      stadium: row.stadium.trim(),
      location: row.location.trim(),
      localPath: row.local_path.trim(),
      fileTitle: row.file_title.trim(),
      license: row.license_short_name.trim(),
      imageDescription: row.image_description.trim(),
    }));
}

function getSelectedLeagues() {
  return Array.from(
    els.leagueOptions.querySelectorAll('input[type="checkbox"]:checked'),
    (input) => input.value
  );
}

function shuffle(items) {
  const copy = [...items];
  for (let i = copy.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [copy[i], copy[j]] = [copy[j], copy[i]];
  }
  return copy;
}

function getAvailableQuestions() {
  const selectedLeagues = new Set(getSelectedLeagues());
  return state.allQuestions.filter((question) => selectedLeagues.has(question.league));
}

function uniqueLocations(questions) {
  return Array.from(new Set(questions.map((question) => question.location))).sort((a, b) =>
    a.localeCompare(b)
  );
}

function updateQuestionLimit() {
  const availableQuestions = getAvailableQuestions();
  const maxQuestions = availableQuestions.length;
  els.questionCount.max = String(Math.max(maxQuestions, 1));

  if (maxQuestions === 0) {
    els.questionHelp.textContent = "Select at least one league with available images.";
    els.startButton.disabled = true;
    return;
  }

  const current = Number.parseInt(els.questionCount.value, 10);
  if (!Number.isFinite(current) || current < 1) {
    els.questionCount.value = String(Math.min(10, maxQuestions));
  } else if (current > maxQuestions) {
    els.questionCount.value = String(maxQuestions);
  }

  els.questionHelp.textContent = `Available questions: ${maxQuestions}`;
  els.startButton.disabled = false;
}

function setStatus(message, tone = "") {
  els.statusMessage.textContent = message;
  els.statusMessage.className = `status ${tone}`.trim();
}

function renderLeagueOptions() {
  const leagues = Array.from(new Set(state.allQuestions.map((question) => question.league))).sort((a, b) =>
    a.localeCompare(b)
  );

  els.leagueOptions.innerHTML = "";

  leagues.forEach((league) => {
    const leagueCount = state.allQuestions.filter((question) => question.league === league).length;
    const label = document.createElement("label");
    label.className = "choice";

    const input = document.createElement("input");
    input.type = "checkbox";
    input.value = league;
    input.checked = true;
    input.addEventListener("change", updateQuestionLimit);

    const text = document.createElement("span");
    text.innerHTML = `<strong>${league}</strong><br><span class="small">${leagueCount} images</span>`;

    label.append(input, text);
    els.leagueOptions.append(label);
  });
}

function buildOptions(question, questionPool) {
  const distractors = shuffle(
    uniqueLocations(questionPool).filter((location) => location !== question.location)
  ).slice(0, Math.max(OPTION_COUNT - 1, 0));

  return shuffle([question.location, ...distractors]);
}

function showImage(question) {
  els.stadiumImage.hidden = true;
  els.missingImage.hidden = true;
  els.stadiumImage.onerror = () => {
    els.stadiumImage.hidden = true;
    els.missingImage.hidden = false;
    els.missingImage.textContent =
      "This image file is missing. That is allowed, so the quiz keeps going and you can still answer from the metadata.";
  };
  els.stadiumImage.onload = () => {
    els.missingImage.hidden = true;
    els.stadiumImage.hidden = false;
  };
  els.stadiumImage.src = encodeURI(question.localPath);
}

function renderQuestion() {
  const question = state.quizQuestions[state.currentIndex];
  const questionPool = getAvailableQuestions();
  state.answered = false;

  els.progressLabel.textContent = `Question ${state.currentIndex + 1} / ${state.quizQuestions.length}`;
  els.scoreLabel.textContent = `Score: ${state.score}`;
  els.leagueLabel.textContent = `${question.league} • ${question.team} • ${question.stadium}`;
  els.answerOptions.innerHTML = "";
  els.answerFeedback.textContent = "";
  els.answerFeedback.className = "feedback";
  els.nextButton.disabled = true;

  showImage(question);

  buildOptions(question, questionPool).forEach((location) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "option";
    button.textContent = location;
    button.addEventListener("click", () => handleAnswer(location));
    els.answerOptions.append(button);
  });
}

function handleAnswer(selectedLocation) {
  if (state.answered) {
    return;
  }

  const question = state.quizQuestions[state.currentIndex];
  const isCorrect = selectedLocation === question.location;
  state.answered = true;

  if (isCorrect) {
    state.score += 1;
  }

  state.results.push({
    question,
    selectedLocation,
    isCorrect,
  });

  Array.from(els.answerOptions.children).forEach((button) => {
    button.disabled = true;
    const isAnswer = button.textContent === question.location;
    const isPicked = button.textContent === selectedLocation;

    if (isAnswer) {
      button.classList.add("correct");
    } else if (isPicked) {
      button.classList.add("wrong");
    }
  });

  els.answerFeedback.classList.add(isCorrect ? "correct" : "wrong");
  els.answerFeedback.innerHTML = isCorrect
    ? `Correct.<span class="answer-note">${question.stadium} is in ${question.location}.</span>`
    : `Wrong.<span class="answer-note">Correct answer: ${question.location}. Stadium: ${question.stadium}.</span>`;

  els.scoreLabel.textContent = `Score: ${state.score}`;
  els.nextButton.disabled = false;
}

function showSummary() {
  els.quizStage.hidden = true;
  els.summaryStage.hidden = false;

  const total = state.quizQuestions.length;
  const percent = total === 0 ? 0 : Math.round((state.score / total) * 100);
  els.summaryBox.innerHTML = `
    <strong>${state.score} / ${total}</strong> correct<br>
    <span class="small">${percent}% accuracy</span>
  `;

  els.resultsList.innerHTML = "";
  state.results.forEach((result, index) => {
    const item = document.createElement("div");
    item.className = `result-item ${result.isCorrect ? "correct" : "wrong"}`;
    item.innerHTML = `
      <strong>${index + 1}. ${result.question.stadium}</strong><br>
      <span class="small">
        ${result.question.team} • ${result.question.league}<br>
        Your answer: ${result.selectedLocation} • Correct: ${result.question.location}
      </span>
    `;
    els.resultsList.append(item);
  });
}

function nextQuestion() {
  if (!state.answered) {
    return;
  }

  if (state.currentIndex + 1 >= state.quizQuestions.length) {
    showSummary();
    return;
  }

  state.currentIndex += 1;
  renderQuestion();
}

function resetView() {
  state.quizQuestions = [];
  state.results = [];
  state.currentIndex = 0;
  state.score = 0;
  state.answered = false;

  els.emptyState.hidden = false;
  els.quizStage.hidden = true;
  els.summaryStage.hidden = true;
  els.answerOptions.innerHTML = "";
  els.answerFeedback.textContent = "";
  els.statusMessage.textContent = "";
}

function startQuiz() {
  const availableQuestions = getAvailableQuestions();
  const requestedCount = Number.parseInt(els.questionCount.value, 10);

  if (availableQuestions.length === 0) {
    setStatus("No questions are available for the current league selection.", "error");
    return;
  }

  if (!Number.isFinite(requestedCount) || requestedCount < 1) {
    setStatus("Choose a valid number of questions.", "error");
    return;
  }

  const questionCount = Math.min(requestedCount, availableQuestions.length);
  const shuffled = shuffle(availableQuestions);

  state.quizQuestions = shuffled.slice(0, questionCount);
  state.results = [];
  state.currentIndex = 0;
  state.score = 0;
  state.answered = false;

  els.emptyState.hidden = true;
  els.summaryStage.hidden = true;
  els.quizStage.hidden = false;
  setStatus(`Quiz started with ${questionCount} question${questionCount === 1 ? "" : "s"}.`, "success");
  renderQuestion();
}

async function loadData() {
  try {
    const response = await fetch(DATA_URL, { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const csvText = await response.text();
    const rows = parseCsv(csvText);
    state.allQuestions = normalizeQuestions(rows);

    if (state.allQuestions.length === 0) {
      throw new Error("No quiz rows found in catalog.");
    }

    renderLeagueOptions();
    updateQuestionLimit();

    const leagueCount = new Set(state.allQuestions.map((question) => question.league)).size;
    els.datasetSummary.textContent = `${state.allQuestions.length} image prompts across ${leagueCount} leagues.`;
    setStatus("Quiz data loaded.", "success");
  } catch (error) {
    els.datasetSummary.textContent = "Quiz data could not be loaded.";
    setStatus(
      "Failed to load ./data/stadium_images_catalog.csv. When testing locally, use a static server instead of opening the file directly.",
      "error"
    );
    console.error(error);
  }
}

els.startButton.addEventListener("click", startQuiz);
els.resetButton.addEventListener("click", () => {
  Array.from(els.leagueOptions.querySelectorAll('input[type="checkbox"]')).forEach((input) => {
    input.checked = true;
  });
  els.questionCount.value = "10";
  updateQuestionLimit();
  resetView();
});
els.nextButton.addEventListener("click", nextQuestion);
els.playAgainButton.addEventListener("click", () => {
  els.summaryStage.hidden = true;
  startQuiz();
});
els.questionCount.addEventListener("input", updateQuestionLimit);

resetView();
loadData();
