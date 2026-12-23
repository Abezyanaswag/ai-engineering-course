import {getLlama, LlamaChatSession} from "node-llama-cpp";
import {readFileSync} from "node:fs";

const job = JSON.parse(readFileSync(0, "utf8"));
const llama = await getLlama({gpu:false, build:"never"});
const model = await llama.loadModel({modelPath:process.argv[2]});
const context = await model.createContext({contextSize:1024, sequences:1, threads:4});
try {
    const labels = ["A","B"];
    const options = job.allowed.map((a,i)=>labels[i]);
    const grammar = await llama.createGrammar({grammar:'root ::= '+options.map(x=>JSON.stringify(x)).join(' | ')});
    const names = {status:"Статус",search:"Документы",request:"Запросить осмотр",finish:"Только справка"};
    const facts = job.observations.filter(x=>x.tool).map(x=>x.tool==="MCP/status"
        ? x.result.id+" "+x.result.status : x.result.map(h=>h.source).join(",") || "Нет документов");
    const prompt = job.task.slice(0,350)+"\nФакты: "+facts.join("; ")+"\nСледующий шаг? "+
        job.allowed.map((a,i)=>labels[i]+" "+names[a]).join(", ");
    const chat = new LlamaChatSession({contextSequence:context.getSequence(),systemPrompt:"Выбери действие."});
    const answer = await chat.prompt(prompt,{grammar,temperature:0,maxTokens:1});
    console.log(JSON.stringify({action:job.allowed[labels.indexOf(answer.trim())]}));
} finally {
    await context.dispose();
    await model.dispose();
    await llama.dispose();
}
